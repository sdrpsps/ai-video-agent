from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Checkpointer, interrupt

from ai_video_agent.agents.video_spec_agent import generate_video_spec
from ai_video_agent.application.audio_nodes import prepare_audio
from ai_video_agent.application.project_nodes import (
    begin_project_build,
    build_video_project,
)
from ai_video_agent.domain.design_choice import DesignChoiceResponse
from ai_video_agent.domain.schemas import (
    DesignChoiceOption,
    DesignInterruptPayload,
    VideoState,
    VideoWorkflowInput,
)
from ai_video_agent.infrastructure.run_workspace import prepare_run_workspace, resolve_run_paths
from ai_video_agent.infrastructure.sandbox_review import run_sandbox_review
from ai_video_agent.infrastructure.storage import (
    save_design_artifact,
    save_project_state,
    save_sandbox_review_report,
    save_script_artifact,
)
from ai_video_agent.infrastructure.video_project import validate_video_project


DESIGN_CHOICE = DesignInterruptPayload(
    question="你想怎样设计这个视频？",
    options=[
        DesignChoiceOption(
            value="default",
            label="使用默认设计",
            description="采用预设的配色、字体和版式。",
        ),
        DesignChoiceOption(
            value="custom",
            label="自定义设计",
            description="调整配色、字体和版式。",
        ),
    ],
    instruction="选择默认设计，或提交要覆盖的自定义 Markdown。",
    response_schema=DesignChoiceResponse.model_json_schema(),
)


def initialize_run(request: VideoWorkflowInput, config: RunnableConfig) -> VideoState:
    """为 CLI 和 Agent Server 提交的请求初始化状态及产物目录。"""
    state: VideoState = {
        "thread_id": None,
        "run_id": None,
        "script": request.script,
        "design_source": "pending",
        "custom_design_markdown": None,
        "design_path": None,
        "video_spec_path": None,
        "audio_manifest_path": None,
        "audio_paths": [],
        "script_path": None,
        "project_state_path": None,
        "project_path": None,
        "timeline_duration_seconds": 0.0,
        "sandbox_review_report_path": None,
        "review_snapshot_paths": [],
        "preview_vendor_path": None,
        "output_path": None,
        "stage": "RECEIVED",
        "scene_count": 0,
        "errors": [],
    }
    try:
        thread_id = config.get("configurable", {}).get("thread_id")
        if not isinstance(thread_id, str) or not thread_id:
            raise ValueError("运行配置中缺少 Thread ID")
        state["thread_id"] = thread_id
        state["run_id"] = prepare_run_workspace()
    except (OSError, ValueError) as error:
        state["stage"] = "FAILED"
        state["errors"] = [f"初始化任务失败：{error}"]
    return state


def has_failed(state: VideoState) -> bool:
    return state["stage"] == "FAILED"


def mark_waiting_for_design(state: VideoState) -> dict[str, object]:
    if has_failed(state):
        return {}
    return {"stage": "WAITING_FOR_DESIGN"}


def request_design_choice(_state: VideoState) -> dict[str, object]:
    """等待客户端选择，验证答案后继续当前任务。"""
    choice = interrupt(
        DESIGN_CHOICE.model_dump(mode="json"),
        response_schema=DesignChoiceResponse,
    )
    return {
        "design_source": choice.design_source,
        "custom_design_markdown": choice.design_markdown,
    }


def prepare_design(state: VideoState) -> dict[str, object]:
    """将默认设计或合并后的自定义设计写入当前任务。"""
    if state["stage"] == "FAILED":
        return {}
    if state["design_source"] == "pending":
        return {
            "stage": "FAILED",
            "errors": ["尚未确认设计选择，无法生成 VideoSpec。"],
        }
    try:
        choice = DesignChoiceResponse(
            design_source=state["design_source"],
            design_markdown=state.get("custom_design_markdown"),
        )
        paths = resolve_run_paths(state["run_id"])
        return {
            "design_path": save_design_artifact(paths, choice),
            "stage": "DESIGN_READY",
        }
    except (OSError, ValueError) as error:
        return {"stage": "FAILED", "errors": [f"准备设计失败：{error}"]}


def validate_project(state: VideoState) -> dict[str, object]:
    """检查任务产物、画面、配音和整幕字幕是否对齐。"""

    if state["stage"] == "FAILED":
        return {}

    missing = []
    if not state.get("design_path"):
        missing.append("design_path")
    if not state["video_spec_path"]:
        missing.append("video_spec_path")
    if not state.get("audio_manifest_path"):
        missing.append("audio_manifest_path")
    if not state.get("audio_paths"):
        missing.append("audio_paths")
    if not state["project_path"]:
        missing.append("project_path")

    if missing:
        return {
            "stage": "FAILED",
            "errors": [f"有声工程检查失败，缺少：{', '.join(missing)}"],
        }
    try:
        paths = resolve_run_paths(state["run_id"])
        if state["audio_manifest_path"] != str(paths.audio_manifest):
            raise ValueError("状态中的音频清单不属于当前任务")
        if state["project_path"] != str(paths.video_project):
            raise ValueError("状态中的视频工程不属于当前任务")
        summary = validate_video_project(paths)
        expected_paths = [str(paths.audio_root / f"{scene_id}.wav") for scene_id in summary.scene_ids]
        if state["audio_paths"] != expected_paths:
            raise ValueError("状态中的音频路径与当前任务的清单不一致")
        if state.get("timeline_duration_seconds") != summary.duration_seconds:
            raise ValueError("状态中的时间轴总时长与工程不一致")
    except (OSError, ValueError) as error:
        return {"stage": "FAILED", "errors": [f"有声工程检查失败：{error}"]}
    return {"stage": "VALIDATING"}


def route_after_validation(state: VideoState) -> str:
    """根据错误列表选择成功分支或失败分支。"""

    if state["stage"] == "FAILED" or state["errors"]:
        return "fail_demo"
    return "begin_sandbox_review"


def begin_sandbox_review(state: VideoState) -> dict[str, object]:
    if has_failed(state):
        return {}
    return {"stage": "REVIEWING"}


def sandbox_review(state: VideoState) -> dict[str, object]:
    """生成审核截图，保存报告并把产物交给人工审核。"""
    if has_failed(state):
        return {}
    try:
        paths = resolve_run_paths(state["run_id"])
        if state["stage"] != "REVIEWING" or state["project_path"] != str(paths.video_project):
            raise ValueError("缺少当前任务已校验的视频工程")
        result = run_sandbox_review(paths)
        report_path = save_sandbox_review_report(paths, result.to_dict())
    except (OSError, RuntimeError, ValueError) as error:
        return {"stage": "FAILED", "errors": [f"OpenSandbox 工程审核失败：{error}"]}
    if not result.ok:
        return {
            "stage": "FAILED",
            "sandbox_review_report_path": report_path,
            "review_snapshot_paths": [],
            "preview_vendor_path": None,
            "errors": [result.error or "沙箱审核产物不完整"],
        }
    return {
        "stage": "REVIEW_READY",
        "sandbox_review_report_path": report_path,
        "review_snapshot_paths": list(result.snapshot_paths),
        "preview_vendor_path": result.preview_vendor_path,
    }


def fail_demo(state: VideoState) -> dict[str, object]:
    """失败分支：保留错误并结束本次教学运行。"""

    return {"stage": "FAILED"}


def build_demo_graph(*, checkpointer: Checkpointer = None):
    """创建支持在设计选择处暂停的状态图。"""
    builder = StateGraph(VideoState, input_schema=VideoWorkflowInput)

    # 节点
    builder.add_node("initialize_run", initialize_run)
    builder.add_node("save_script", save_script_artifact)
    builder.add_node("mark_waiting_for_design", mark_waiting_for_design)
    builder.add_node("save_waiting_state", save_project_state)
    builder.add_node("request_design_choice", request_design_choice)
    builder.add_node("prepare_design", prepare_design)
    builder.add_node("save_video_spec", generate_video_spec)
    builder.add_node("prepare_audio", prepare_audio)
    builder.add_node("begin_project_build", begin_project_build)
    builder.add_node("build_project", build_video_project)
    builder.add_node("validate_project", validate_project)
    builder.add_node("begin_sandbox_review", begin_sandbox_review)
    builder.add_node("sandbox_review", sandbox_review)
    builder.add_node("fail_demo", fail_demo)
    builder.add_node("save_project_state", save_project_state)

    # 边
    builder.add_edge(START, "initialize_run")
    builder.add_conditional_edges(
        "initialize_run",
        has_failed,
        {True: END, False: "save_script"},
    )
    builder.add_edge("save_script", "mark_waiting_for_design")
    builder.add_edge("mark_waiting_for_design", "save_waiting_state")
    builder.add_conditional_edges(
        "save_waiting_state",
        has_failed,
        {True: END, False: "request_design_choice"},
    )
    builder.add_edge("request_design_choice", "prepare_design")
    builder.add_edge("prepare_design", "save_video_spec")
    builder.add_edge("save_video_spec", "prepare_audio")
    builder.add_edge("prepare_audio", "begin_project_build")
    builder.add_edge("begin_project_build", "build_project")
    builder.add_edge("build_project", "validate_project")
    builder.add_conditional_edges(
        "validate_project",
        route_after_validation,
        {"begin_sandbox_review": "begin_sandbox_review", "fail_demo": "fail_demo"},
    )
    builder.add_edge("begin_sandbox_review", "sandbox_review")
    builder.add_edge("sandbox_review", "save_project_state")
    builder.add_edge("fail_demo", "save_project_state")
    builder.add_edge("save_project_state", END)

    return builder.compile(checkpointer=checkpointer)
