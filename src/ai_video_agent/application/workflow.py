from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Checkpointer, interrupt

from ai_video_agent.agents.video_spec_agent import generate_video_spec
from ai_video_agent.application.audio_nodes import prepare_audio
from ai_video_agent.application.project_nodes import (
    begin_project_build,
    build_video_project,
    revise_project,
)
from ai_video_agent.domain.design_choice import DesignChoiceResponse
from ai_video_agent.domain.schemas import (
    DesignChoiceOption,
    DesignInterruptPayload,
    VideoState,
    VideoWorkflowInput,
)
from ai_video_agent.domain.video_review import (
    MAX_REVISIONS,
    FinalApprovalResponse,
    ReviewDecisionOption,
    ReviewDecisionResponse,
    ReviewInterruptPayload,
)
from ai_video_agent.infrastructure.run_workspace import prepare_run_workspace, resolve_run_paths
from ai_video_agent.infrastructure.sandbox_render import run_sandbox_render
from ai_video_agent.infrastructure.sandbox_review import run_sandbox_review
from ai_video_agent.infrastructure.storage import (
    save_design_artifact,
    save_project_state,
    save_sandbox_render_report,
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

APPROVE_OPTION = ReviewDecisionOption(
    value="approve", label="通过审核", description="批准当前工程并开始渲染最终视频。",
)
REVISION_OPTION = ReviewDecisionOption(
    value="request_revision", label="反馈修改", description="根据具体意见调整画面并重新截图。",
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
        "review_decision": "pending",
        "review_feedback": None,
        "review_count": 0,
        "sandbox_render_report_path": None,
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
    return {
        "stage": "REVIEWING",
        "sandbox_review_report_path": None,
        "review_snapshot_paths": [],
        "preview_vendor_path": None,
        "review_decision": "pending",
    }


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


def mark_waiting_for_review(state: VideoState) -> dict[str, object]:
    if has_failed(state):
        return {}
    return {"stage": "WAITING_FOR_REVIEW"}


def request_video_review(state: VideoState) -> dict[str, object]:
    """用当前截图中断，在原 Thread 上接收审核决定。"""
    if has_failed(state):
        return {}
    report = state.get("sandbox_review_report_path")
    project = state.get("project_path")
    snapshots = state.get("review_snapshot_paths", [])
    if state["stage"] != "WAITING_FOR_REVIEW" or not report or not project or len(snapshots) != 4:
        return {"stage": "FAILED", "errors": ["视频审核上下文不完整"]}

    count = state.get("review_count", 0)
    can_revise = count < MAX_REVISIONS
    schema = ReviewDecisionResponse if can_revise else FinalApprovalResponse
    prompt = ReviewInterruptPayload(
        question="请检查四张审核截图，再提交审核决定。",
        report_path=report,
        project_path=project,
        snapshot_paths=snapshots,
        review_count=count,
        options=[APPROVE_OPTION, REVISION_OPTION] if can_revise else [APPROVE_OPTION],
        instruction="本课可修改一轮，反馈需描述具体的画面调整。" if can_revise else "本课的一轮修改已完成。",
        response_schema=schema.model_json_schema(),
    )
    answer = schema.model_validate(interrupt(prompt.model_dump(mode="json"), response_schema=schema))
    if isinstance(answer, ReviewDecisionResponse) and answer.decision == "request_revision":
        return {"review_decision": answer.decision, "review_feedback": answer.feedback}
    return {"review_decision": answer.decision}


def route_review_decision(state: VideoState) -> str:
    if has_failed(state):
        return "fail_demo"
    if state.get("review_decision") == "approve":
        return "approve_project"
    if state.get("review_decision") == "request_revision":
        return "begin_revision"
    return "fail_demo"


def begin_revision(state: VideoState) -> dict[str, object]:
    count = state.get("review_count", 0)
    if count >= MAX_REVISIONS or not state.get("review_feedback"):
        return {"stage": "FAILED", "errors": ["本轮审核无法再接受修改请求"]}
    return {"stage": "REVISING", "review_count": count + 1}


def approve_project(state: VideoState) -> dict[str, object]:
    if state.get("review_decision") != "approve":
        return {"stage": "FAILED", "errors": ["未收到通过审核的决定"]}
    return {"stage": "APPROVED"}


def begin_sandbox_render(state: VideoState) -> dict[str, object]:
    if has_failed(state):
        return {}
    if state["stage"] != "APPROVED" or state.get("review_decision") != "approve":
        return {"stage": "FAILED", "errors": ["只有通过人工审核的工程才能渲染"]}
    return {"stage": "RENDERING", "sandbox_render_report_path": None, "output_path": None}


def sandbox_render(state: VideoState) -> dict[str, object]:
    if has_failed(state):
        return {}
    try:
        paths = resolve_run_paths(state["run_id"])
        if (
            state["stage"] != "RENDERING"
            or state.get("review_decision") != "approve"
            or state.get("project_path") != str(paths.video_project)
        ):
            raise ValueError("缺少当前任务已批准的工程")
        summary = validate_video_project(paths)
        if summary.duration_seconds != state.get("timeline_duration_seconds"):
            raise ValueError("待渲染工程的总时长与已审核的时间轴不一致")
        result = run_sandbox_render(paths)
        report_path = save_sandbox_render_report(paths, result.to_dict())
    except (OSError, RuntimeError, ValueError) as error:
        return {"stage": "FAILED", "errors": [f"OpenSandbox 最终渲染失败：{error}"]}
    if not result.ok:
        return {
            "stage": "FAILED",
            "sandbox_render_report_path": report_path,
            "errors": [result.error or "最终视频产物不完整"],
        }
    return {
        "stage": "COMPLETED",
        "sandbox_render_report_path": report_path,
        "output_path": result.output_path,
    }


def fail_demo(state: VideoState) -> dict[str, object]:
    """失败分支：保留错误并结束本次教学运行。"""

    return {"stage": "FAILED", "errors": state.get("errors") or ["工作流未进入有效的审核阶段"]}


def build_demo_graph(*, checkpointer: Checkpointer = None):
    """创建在设计和审核时暂停、批准后渲染最终视频的工作流。"""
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
    builder.add_node("mark_waiting_for_review", mark_waiting_for_review)
    builder.add_node("save_waiting_review_state", save_project_state)
    builder.add_node("request_video_review", request_video_review)
    builder.add_node("begin_revision", begin_revision)
    builder.add_node("revise_project", revise_project)
    builder.add_node("approve_project", approve_project)
    builder.add_node("begin_sandbox_render", begin_sandbox_render)
    builder.add_node("sandbox_render", sandbox_render)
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
    builder.add_conditional_edges(
        "sandbox_review",
        has_failed,
        {True: "fail_demo", False: "mark_waiting_for_review"},
    )
    builder.add_edge("mark_waiting_for_review", "save_waiting_review_state")
    builder.add_edge("save_waiting_review_state", "request_video_review")
    builder.add_conditional_edges(
        "request_video_review",
        route_review_decision,
        {
            "approve_project": "approve_project",
            "begin_revision": "begin_revision",
            "fail_demo": "fail_demo",
        },
    )
    builder.add_edge("begin_revision", "revise_project")
    builder.add_edge("revise_project", "validate_project")
    builder.add_edge("approve_project", "begin_sandbox_render")
    builder.add_edge("begin_sandbox_render", "sandbox_render")
    builder.add_edge("sandbox_render", "save_project_state")
    builder.add_edge("fail_demo", "save_project_state")
    builder.add_edge("save_project_state", END)

    return builder.compile(checkpointer=checkpointer)
