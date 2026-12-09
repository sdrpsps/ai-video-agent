"""提交独立视频任务并读取 Agent Server 的阶段事件。"""

import argparse
import sys
from collections.abc import Mapping
from pathlib import Path

from httpx import HTTPError, Timeout, TimeoutException
from langgraph_sdk import get_sync_client
from langgraph_sdk.errors import LangGraphError
from langgraph_sdk.schema import RunCreateMetadata
from pydantic import ValidationError

from ai_video_agent.config.settings import AgentServerSettings
from ai_video_agent.domain.schemas import VideoRequest

DEFAULT_SCRIPT = (
    "为什么泡茶时香气会先飘出来？热水让茶叶中的挥发性物质更容易进入空气。"
    "水温降低后，香气的扩散变慢，我们也更容易尝到茶汤本身的味道。"
)


def submit_video_workflow(
    request: VideoRequest, settings: AgentServerSettings
) -> Mapping[str, object]:
    """提交无 Thread 请求，并返回成功或失败的最终状态。"""
    api = get_sync_client(
        url=str(settings.url),
        timeout=Timeout(10.0, read=settings.timeout_seconds),
    )
    stage = None
    final_state: Mapping[str, object] = {}

    def print_run_id(metadata: RunCreateMetadata) -> None:
        print(f"Agent Server Run ID：{metadata['run_id']}", flush=True)

    for event in api.runs.stream(
        thread_id=None,
        assistant_id=settings.graph_id,
        input=request.model_dump(),
        stream_mode="values",
        on_disconnect="continue",
        on_run_created=print_run_id,
    ):
        if event.event == "error":
            message = event.data.get("message") if isinstance(event.data, Mapping) else event.data
            raise RuntimeError(str(message or "Agent Server 执行任务失败"))
        if event.event != "values" or not isinstance(event.data, Mapping):
            continue

        final_state = event.data
        next_stage = final_state.get("stage")
        if isinstance(next_stage, str) and next_stage != stage:
            stage = next_stage
            print(f"[阶段] {stage}", flush=True)

    if stage not in {"COMPLETED", "FAILED"}:
        raise RuntimeError("事件流已结束，Agent Server 没有返回最终状态")
    return final_state


def main() -> None:
    parser = argparse.ArgumentParser(description="通过 Agent Server 生成视频工程")
    parser.add_argument("--script", default=DEFAULT_SCRIPT, help="最终中文口播稿")
    args = parser.parse_args()

    try:
        settings = AgentServerSettings()
    except ValidationError as error:
        fields = (f"AGENT_SERVER_{item['loc'][0].upper()}" for item in error.errors())
        raise SystemExit(f"Agent Server 配置无效，请检查 {'、'.join(fields)}") from None

    try:
        request = VideoRequest(script=args.script)
    except ValidationError as error:
        parser.error(error.errors()[0]["msg"])

    try:
        result = submit_video_workflow(request, settings)
    except TimeoutException:
        raise SystemExit("连接 Agent Server 或等待任务进度超时。") from None
    except (HTTPError, LangGraphError, RuntimeError) as error:
        raise SystemExit(f"Agent Server 调用失败：{error}") from None

    if run_id := result.get("run_id"):
        print(f"业务 Run ID：{run_id}")
    if isinstance(state_path := result.get("project_state_path"), str):
        print(f"任务目录：{Path(state_path).parent}")
    if project_path := result.get("project_path"):
        print(f"工程路径：{project_path}")

    if result["stage"] == "FAILED":
        errors = result.get("errors")
        if isinstance(errors, list) and errors:
            for error in errors:
                print(f"- {error}", file=sys.stderr)
        else:
            print("任务失败，Agent Server 没有返回具体错误。", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
