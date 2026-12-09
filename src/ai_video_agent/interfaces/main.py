import json

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import ValidationError

from ai_video_agent.application.workflow import build_demo_graph
from ai_video_agent.domain.schemas import VideoWorkflowInput


def main() -> None:
    """本地演示从设计选择处恢复，运行到设计落盘。"""

    raw_request = {
        "script": (
            "一个可靠的Agent工作流，不是让模型一次完成所有事情。"
            "第一，状态记录任务走到了哪里。"
            "第二，文件保存可以交给下一阶段的正式产物。"
            "第三，确定性程序负责检查结果是否真的合格。"
        ),
    }

    try:
        request = VideoWorkflowInput.model_validate(raw_request)
    except ValidationError as error:
        print("输入验证失败:")
        for err in error.errors():
            print(f"字段: {err['loc'][0]}, 错误: {err['msg']}")
        raise SystemExit(1) from None

    graph = build_demo_graph(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "local-design-demo"}}
    result = graph.invoke(request.model_dump(), config)
    if result["stage"] == "FAILED":
        for error in result["errors"]:
            print(f"- {error}")
        raise SystemExit(1)

    snapshot = graph.get_state(config)
    print(f"当前阶段：{result['stage']}")
    print(f"Thread ID：{result['thread_id']}")
    print(f"业务 Run ID：{result['run_id']}")
    print(f"脚本路径：{result['script_path']}")
    print(f"状态路径：{result['project_state_path']}")
    print(f"待继续节点：{', '.join(snapshot.next)}")
    for item in snapshot.interrupts:
        print(json.dumps(item.value, ensure_ascii=False, indent=2))

    resumed = graph.invoke(
        Command(resume={"design_source": "default"}),
        config,
        interrupt_after=["prepare_design"],
    )
    if resumed["stage"] != "DESIGN_READY":
        raise SystemExit("\n".join(resumed["errors"]) or "未能准备设计")
    print(f"恢复后阶段：{resumed['stage']}")
    print(f"设计文件：{resumed['design_path']}")
