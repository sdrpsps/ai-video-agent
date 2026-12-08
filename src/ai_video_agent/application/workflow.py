from langgraph.graph import END, START, StateGraph

from ai_video_agent.agents.video_spec_agent import generate_video_spec
from ai_video_agent.application.project_nodes import (
    begin_project_build,
    build_video_project,
)
from ai_video_agent.domain.schemas import VideoRequest, VideoState
from ai_video_agent.infrastructure.run_workspace import prepare_run_workspace
from ai_video_agent.infrastructure.storage import (
    render_demo,
    save_project_state,
    save_script_artifact,
)


def initialize_run(request: VideoRequest) -> VideoState:
    """为 CLI 和 Agent Server 提交的请求初始化状态及产物目录。"""
    state: VideoState = {
        "thread_id": None,
        "run_id": None,
        "script": request.script,
        "design_source": request.design_source,
        "video_spec_path": None,
        "script_path": None,
        "project_state_path": None,
        "project_path": None,
        "output_path": None,
        "stage": "RECEIVED",
        "scene_count": 0,
        "errors": [],
    }
    try:
        state["run_id"] = prepare_run_workspace()
    except (OSError, ValueError) as error:
        state["stage"] = "FAILED"
        state["errors"] = [f"创建独立运行目录失败：{error}"]
    return state


def route_after_initialization(state: VideoState) -> str:
    return END if state["stage"] == "FAILED" else "save_script"


def prepare_design(state: VideoState) -> dict[str, object]:
    """假节点：表示设计已经准备好了。"""
    if state["stage"] == "FAILED":
        return {}
    return {"stage": "DESIGN_READY"}


def complete_demo(state: VideoState) -> dict[str, object]:
    """假节点：接收用户请求，更新工作流状态"""
    if state["stage"] == "FAILED":
        return {}
    return {"stage": "COMPLETED"}


def validate_demo(state: VideoState) -> dict[str, object]:
    """假节点：检查教学版 VideoSpec 和工程路径是否已经准备好。"""

    if state["stage"] == "FAILED":
        return {}

    missing = []
    if not state["video_spec_path"]:
        missing.append("video_spec_path")
    if not state["project_path"]:
        missing.append("project_path")

    if missing:
        return {
            "stage": "FAILED",
            "errors": [f"教学版检查失败，缺少：{', '.join(missing)}"],
        }
    return {"stage": "VALIDATING"}


def route_after_validation(state: VideoState) -> str:
    """根据错误列表选择成功分支或失败分支。"""

    if state["stage"] == "FAILED" or state["errors"]:
        return "fail_demo"
    return "render_demo"


def fail_demo(state: VideoState) -> dict[str, object]:
    """失败分支：保留错误并结束本次教学运行。"""

    return {"stage": "FAILED"}


def build_demo_graph():
    """创建线性的状态图"""
    builder = StateGraph(VideoState, input_schema=VideoRequest)

    # 节点
    builder.add_node("initialize_run", initialize_run)
    builder.add_node("save_script", save_script_artifact)
    builder.add_node("prepare_design", prepare_design)
    builder.add_node("save_video_spec", generate_video_spec)
    builder.add_node("begin_project_build", begin_project_build)
    builder.add_node("build_project", build_video_project)
    builder.add_node("validate_demo", validate_demo)
    builder.add_node("render_demo", render_demo)
    builder.add_node("complete_demo", complete_demo)
    builder.add_node("fail_demo", fail_demo)
    builder.add_node("save_project_state", save_project_state)

    # 边
    builder.add_edge(START, "initialize_run")
    builder.add_conditional_edges(
        "initialize_run",
        route_after_initialization,
        {"save_script": "save_script", END: END},
    )
    builder.add_edge("save_script", "prepare_design")
    builder.add_edge("prepare_design", "save_video_spec")
    builder.add_edge("save_video_spec", "begin_project_build")
    builder.add_edge("begin_project_build", "build_project")
    builder.add_edge("build_project", "validate_demo")
    builder.add_conditional_edges(
        "validate_demo",
        route_after_validation,
        {"render_demo": "render_demo", "fail_demo": "fail_demo"},
    )
    builder.add_edge("render_demo", "complete_demo")
    builder.add_edge("complete_demo", "save_project_state")
    builder.add_edge("fail_demo", "save_project_state")
    builder.add_edge("save_project_state", END)

    return builder.compile()
