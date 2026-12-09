"""提交视频任务并读取 Agent Server 保存的设计选择中断。"""

import argparse
import sys
from collections.abc import Mapping
from pathlib import Path

from httpx import HTTPError, Timeout, TimeoutException
from langgraph_sdk import get_sync_client
from langgraph_sdk.errors import LangGraphError
from langgraph_sdk.schema import RunCreateMetadata, ThreadState
from pydantic import ValidationError

from ai_video_agent.config.settings import AgentServerSettings
from ai_video_agent.domain.schemas import DesignInterruptPayload, VideoWorkflowInput

DEFAULT_SCRIPT = (
    "为什么泡茶时香气会先飘出来？热水让茶叶中的挥发性物质更容易进入空气。"
    "水温降低后，香气的扩散变慢，我们也更容易尝到茶汤本身的味道。"
)


def submit_video_workflow(
    request: VideoWorkflowInput, settings: AgentServerSettings
) -> ThreadState:
    """在新 Thread 中运行到设计选择，再读取最新的 Checkpoint。"""
    api = get_sync_client(
        url=str(settings.url),
        timeout=Timeout(10.0, read=settings.timeout_seconds),
    )
    thread = api.threads.create(
        graph_id=settings.graph_id,
        metadata={"__name__": "视频设计选择"},
    )
    thread_id = thread["thread_id"]
    print(f"Thread ID：{thread_id}", flush=True)
    stage = None

    def print_run_id(metadata: RunCreateMetadata) -> None:
        print(f"Agent Server Run ID：{metadata['run_id']}", flush=True)

    for event in api.runs.stream(
        thread_id=thread_id,
        assistant_id=settings.graph_id,
        input=request.model_dump(),
        stream_mode="values",
        on_disconnect="continue",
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


def main() -> None:
    parser = argparse.ArgumentParser(description="提交口播稿并查看设计选择")
    parser.add_argument("--script", default=DEFAULT_SCRIPT, help="最终中文口播稿")
    args = parser.parse_args()

    try:
        settings = AgentServerSettings()
    except ValidationError as error:
        fields = (f"AGENT_SERVER_{item['loc'][0].upper()}" for item in error.errors())
        raise SystemExit(f"Agent Server 配置无效，请检查 {'、'.join(fields)}") from None

    try:
        request = VideoWorkflowInput(script=args.script)
    except ValidationError as error:
        parser.error(error.errors()[0]["msg"])

    try:
        thread_state = submit_video_workflow(request, settings)
        result = thread_state["values"]
        if not isinstance(result, Mapping):
            raise RuntimeError("Agent Server 没有返回可读取的任务状态")
        stage = result.get("stage")
        if stage not in {"WAITING_FOR_DESIGN", "FAILED"}:
            raise RuntimeError("工作流没有停在设计选择阶段")
        prompt = read_design_prompt(thread_state) if stage == "WAITING_FOR_DESIGN" else None
    except TimeoutException:
        raise SystemExit("连接 Agent Server 或等待任务进度超时。") from None
    except (HTTPError, LangGraphError, RuntimeError) as error:
        raise SystemExit(f"Agent Server 调用失败：{error}") from None

    if run_id := result.get("run_id"):
        print(f"业务 Run ID：{run_id}")
    if isinstance(state_path := result.get("project_state_path"), str):
        print(f"任务目录：{Path(state_path).parent}")
    if prompt is None:
        errors = result.get("errors")
        if isinstance(errors, list) and errors:
            for error in errors:
                print(f"- {error}", file=sys.stderr)
        else:
            print("任务失败，Agent Server 没有返回具体错误。", file=sys.stderr)
        raise SystemExit(1)

    print(f"Checkpoint ID：{thread_state['checkpoint']['checkpoint_id']}")
    print(f"待继续节点：{', '.join(thread_state['next'])}")
    print(prompt.question)
    for option in prompt.options:
        print(f"- {option.label}（{option.value}）{option.description}")
    print("任务已暂停。请保留 Thread ID 以便后续继续。")


if __name__ == "__main__":
    main()
