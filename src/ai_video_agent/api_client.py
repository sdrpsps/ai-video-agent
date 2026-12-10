"""提交视频任务，在原 Thread 上恢复并读取生成进度。"""

import argparse
from collections.abc import Mapping
from pathlib import Path

from httpx import HTTPError, Timeout, TimeoutException
from langgraph_sdk import get_sync_client
from langgraph_sdk.client import SyncLangGraphClient
from langgraph_sdk.errors import LangGraphError
from langgraph_sdk.schema import Command, RunCreateMetadata, ThreadState
from pydantic import ValidationError

from ai_video_agent.config.settings import AgentServerSettings
from ai_video_agent.domain.design_choice import DesignChoiceResponse
from ai_video_agent.domain.schemas import DesignInterruptPayload, VideoWorkflowInput

DEFAULT_SCRIPT = (
    "为什么泡茶时香气会先飘出来？热水让茶叶中的挥发性物质更容易进入空气。"
    "水温降低后，香气的扩散变慢，我们也更容易尝到茶汤本身的味道。"
)


def stream_run(
    api: SyncLangGraphClient,
    *,
    thread_id: str,
    graph_id: str,
    request: VideoWorkflowInput | None = None,
    command: Command | None = None,
) -> ThreadState:
    """读取一次新建或恢复 Run 的阶段及最新检查点。"""
    stage = None

    def print_run_id(metadata: RunCreateMetadata) -> None:
        print(f"Agent Server Run ID：{metadata['run_id']}", flush=True)

    for event in api.runs.stream(
        thread_id=thread_id,
        assistant_id=graph_id,
        input=request.model_dump() if request else None,
        command=command,
        stream_mode="values",
        on_disconnect="continue",
        multitask_strategy="reject",
        on_run_created=print_run_id,
    ):
        if event.event == "error":
            message = event.data
            if isinstance(message, Mapping):
                message = message.get("message")
            raise RuntimeError(str(message or "Agent Server 执行任务失败"))
        if event.event != "values" or not isinstance(event.data, Mapping):
            continue

        next_stage = event.data.get("stage")
        if isinstance(next_stage, str) and next_stage != stage:
            stage = next_stage
            print(f"[阶段] {stage}", flush=True)

    return api.threads.get_state(thread_id)


def read_design_prompt(thread_state: ThreadState) -> DesignInterruptPayload:
    for item in thread_state.get("interrupts", []):
        value = item.get("value")
        if isinstance(value, Mapping) and value.get("kind") == "design_choice":
            try:
                return DesignInterruptPayload.model_validate(value)
            except ValidationError as error:
                raise RuntimeError("Agent Server 返回的设计选项格式无效") from error
    raise RuntimeError("Agent Server 没有返回设计选择中断")


def read_values(thread_state: ThreadState) -> Mapping[str, object]:
    values = thread_state["values"]
    if not isinstance(values, Mapping):
        raise RuntimeError("Agent Server 没有返回可读取的任务状态")
    if values.get("stage") == "FAILED":
        errors = values.get("errors")
        message = "\n".join(map(str, errors)) if isinstance(errors, list) else ""
        raise RuntimeError(message or "视频任务执行失败")
    return values


def main() -> None:
    parser = argparse.ArgumentParser(description="选择设计并生成视频工程")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--script", default=DEFAULT_SCRIPT, help="最终中文口播稿")
    inputs.add_argument("--thread-id", help="直接恢复已在等待设计的 Thread")
    parser.add_argument(
        "--design-source", choices=("default", "custom"), default="default",
        help="设计来源，默认为 default",
    )
    parser.add_argument("--design-file", type=Path, help="自定义设计 Markdown 文件")
    args = parser.parse_args()

    try:
        settings = AgentServerSettings()
    except ValidationError as error:
        fields = (f"AGENT_SERVER_{item['loc'][0].upper()}" for item in error.errors())
        raise SystemExit(f"Agent Server 配置无效，请检查 {'、'.join(fields)}") from None

    try:
        markdown = args.design_file.read_text(encoding="utf-8") if args.design_file else None
        choice = DesignChoiceResponse(design_source=args.design_source, design_markdown=markdown)
        request = VideoWorkflowInput(script=args.script) if args.thread_id is None else None
    except ValidationError as error:
        parser.error(error.errors()[0]["msg"])
    except (OSError, UnicodeError) as error:
        parser.error(f"无法读取设计文件：{error}")

    try:
        api = get_sync_client(
            url=str(settings.url),
            timeout=Timeout(10.0, read=settings.timeout_seconds),
        )
        thread_id = args.thread_id
        if request is not None:
            thread = api.threads.create(
                graph_id=settings.graph_id, metadata={"__name__": "视频生成"}
            )
            thread_id = thread["thread_id"]
            print(f"Thread ID：{thread_id}", flush=True)
            paused = stream_run(api, thread_id=thread_id, graph_id=settings.graph_id, request=request)
        else:
            print(f"Thread ID：{thread_id}", flush=True)
            paused = api.threads.get_state(thread_id)

        state = read_values(paused)
        if state.get("stage") != "WAITING_FOR_DESIGN":
            raise RuntimeError("该 Thread 当前未在等待设计选择")
        read_design_prompt(paused)
        run_id = state.get("run_id")
        if not isinstance(run_id, str):
            raise RuntimeError("任务缺少业务 Run ID")
        print(f"业务 Run ID：{run_id}")
        print(f"Checkpoint ID：{paused['checkpoint']['checkpoint_id']}")
        print(f"提交设计选择：{choice.design_source}", flush=True)

        completed = stream_run(
            api,
            thread_id=thread_id,
            graph_id=settings.graph_id,
            command={"resume": choice.model_dump(exclude_none=True)},
        )
        result = read_values(completed)
        if result.get("run_id") != run_id or result.get("thread_id") != thread_id:
            raise RuntimeError("恢复后的任务与暂停的任务不一致")
        if result.get("stage") not in {"REVIEW_READY", "COMPLETED"}:
            raise RuntimeError("恢复后工作流没有进入终态")
    except TimeoutException:
        raise SystemExit("连接 Agent Server 或等待任务进度超时。") from None
    except (HTTPError, LangGraphError, RuntimeError) as error:
        raise SystemExit(f"Agent Server 调用失败：{error}") from None

    if isinstance(state_path := result.get("project_state_path"), str):
        print(f"任务目录：{Path(state_path).parent}")
    print(f"设计文件：{result.get('design_path')}")
    print(f"分镜文件：{result.get('video_spec_path')}")
    print(f"音频清单：{result.get('audio_manifest_path')}")
    audio_paths = result.get("audio_paths")
    if isinstance(audio_paths, list):
        for path in audio_paths:
            print(f"逐幕音频：{path}")
    print(f"视频工程：{result.get('project_path')}")
    if isinstance(duration := result.get("timeline_duration_seconds"), (int, float)):
        print(f"时间轴总时长：{duration:g} 秒")
    if isinstance(report := result.get("sandbox_review_report_path"), str):
        print(f"沙箱审核报告：{report}")
    if isinstance(snapshots := result.get("review_snapshot_paths"), list):
        for path in snapshots:
            print(f"审核截图：{path}")


if __name__ == "__main__":
    main()
