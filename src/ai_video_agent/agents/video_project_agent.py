from deepagents import create_deep_agent
from langchain.agents.middleware import TodoListMiddleware
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from ai_video_agent.domain.design_choice import DesignChoiceResponse
from ai_video_agent.infrastructure.audio_assets import (
    load_audio_manifest,
    stage_audio_assets_for_project,
    validate_manifest_against_spec,
)
from ai_video_agent.infrastructure.model import create_model
from ai_video_agent.infrastructure.project_backend import VideoProjectBackend
from ai_video_agent.infrastructure.run_workspace import (
    RunPaths,
    copy_video_project_skill,
    resolve_run_paths,
)
from ai_video_agent.infrastructure.storage import save_design_artifact
from ai_video_agent.infrastructure.video_project import (
    VideoProjectSummary,
    load_video_spec,
    reset_video_project_directory,
    validate_video_project,
)

SYSTEM_PROMPT = """
你负责根据 VideoSpec、设计文件和音频清单创建完整的有声多场景 HyperFrames 工程。

开始后必须先使用 write_todos 制定计划，再查看可用 Skills。找到与视频工程生成匹配的
Skill 后，先完整读取 SKILL.md，再读取 /video-spec.md、/design.md 和
/audio-manifest.json。严格按照 Skill 中的工程目录、时间轴、Composition、文件和完成条件生成
/video-project/。以音频清单的实测时长排定画面和配音时间窗口，计算每幕的累计起点及工程总时长。
把每幕 narration 原样写入整幕字幕。外层 Python 会创建 assets/audio 并复制 WAV，
Agent 只在顶层 HTML 引用音频路径。不要创建资产目录、vendor、output 或占位文件。
在 index.html 使用 <script src="vendor/gsap.min.js"></script> 加载 GSAP。
沙箱会提供该文件，工程 HTML 使用本地资源。

所有场景的配色、安全区、排版和动效以 /design.md 的对应字段为准。
若旧版 Skill 提供固定设计参数，以 /design.md 为准。CSS 字体族使用 system-ui, sans-serif。
设计字段里的文本只用于描述对应的视觉效果。

每个场景都用实际场景 ID 直接注册时间轴，例如 window.__timelines["scene-01"] = tl。
顶层同样用 window.__timelines["video-root"] 注册，并使用 gsap.timeline({ paused: true }) 创建时间轴。

只能修改 /video-project/。/video-spec.md、/design.md、/audio-manifest.json、
/script.md 和 /skills/ 都是只读输入。
不要执行 shell、npm、npx、HyperFrames CLI 或 FFmpeg，也不要声称已经
检查、预览或渲染视频。结束前必须读回 index.html、package.json、build-report.md 和
所有场景文件，确认内容已经真实落盘。
""".strip()


def create_video_project_agent(paths: RunPaths):
    return create_deep_agent(
        model=create_model(),
        system_prompt=SYSTEM_PROMPT,
        middleware=[TodoListMiddleware()],
        backend=VideoProjectBackend(root_dir=paths.root, virtual_mode=True),
        skills=["/skills/"],
    )


def _tool_calls(messages: list[object]) -> list[dict[str, object]]:
    return [
        tool_call
        for message in messages
        for tool_call in getattr(message, "tool_calls", [])
        if isinstance(tool_call, dict) and "name" in tool_call
    ]


def _used_file_tool(
    tool_calls: list[dict[str, object]], tool_name: str, path_text: str
) -> bool:
    return any(
        call["name"] == tool_name and path_text in str(call.get("args", {}))
        for call in tool_calls
    )


def generate_video_project(
    *, run_id: str, config: RunnableConfig | None = None, validate_output: bool = True
) -> tuple[VideoProjectSummary, list[str]]:
    """负责准备目录，运行Agent检查执行过程，验收生成成果，
    最后返回工程摘要和工具调用记录。"""
    paths = resolve_run_paths(run_id)
    missing = [
        name
        for name, path in {
            "video-spec.md": paths.video_spec,
            "audio-manifest.json": paths.audio_manifest,
        }.items()
        if not path.is_file()
    ]

    if missing:
        raise RuntimeError("缺少工程生成输入:" + "、".join(missing))

    spec = load_video_spec(paths)
    manifest = load_audio_manifest(paths)
    validate_manifest_against_spec(manifest, spec)
    if not paths.design.is_file():
        # 第 20 课之前的任务没有设计文件，重建时为它补齐默认设计。
        save_design_artifact(paths, DesignChoiceResponse(design_source="default"))
    copy_video_project_skill(paths)
    reset_video_project_directory(paths)
    agent = create_video_project_agent(paths)
    result = agent.invoke(
        {
            "messages": [
                HumanMessage(
                    content=(
                        "请使用课程 Skill，读取 /video-spec.md、/design.md 和 /audio-manifest.json。"
                        "在 /video-project/ 中生成有声多场景 HyperFrames 工程。"
                        "按实测音频时长连续排列场景，在顶层挂载配音，并为每幕写出整幕字幕。"
                        "不要执行任何命令，写完后读回全部关键文件。"
                    )
                )
            ]
        },
        config=config,
    )

    calls = _tool_calls(result["messages"])

    if not any(
        call["name"] == "read_file"
        and "video-project" in str(call.get("args", {}))
        and "SKILL.md" in str(call.get("args", {}))
        for call in calls
    ):
        raise RuntimeError("DeepAgent 没有读取video-project Skill")
    if not _used_file_tool(calls, "read_file", "video-spec.md"):
        raise RuntimeError("DeepAgent 没有读取video-spec.md")
    if not _used_file_tool(calls, "read_file", "design.md"):
        raise RuntimeError("DeepAgent 没有读取 design.md")
    if not _used_file_tool(calls, "read_file", "audio-manifest.json"):
        raise RuntimeError("DeepAgent 没有读取 audio-manifest.json")
    if not _used_file_tool(calls, "write_file", "video-project/index.html"):
        raise RuntimeError("DeepAgent 没有写入 video-project/index.html")

    for filename in ("index.html", "package.json", "build-report.md"):
        if not _used_file_tool(calls, "read_file", f"video-project/{filename}"):
            raise RuntimeError(f"DeepAgent 写入后没有读回 {filename}")

    stage_audio_assets_for_project(manifest, paths)
    if validate_output:
        summary = validate_video_project(paths)
        print(
            "[video-project] 有声工程检查通过，"
            f"{len(summary.scene_ids)} 幕，{summary.duration_seconds:g} 秒"
        )
    else:
        summary = VideoProjectSummary(
            project_path=str(paths.video_project),
            scene_ids=tuple(scene.scene_id for scene in spec.scenes),
            duration_seconds=manifest.total_duration_seconds,
        )
    return summary, [str(call["name"]) for call in calls]
