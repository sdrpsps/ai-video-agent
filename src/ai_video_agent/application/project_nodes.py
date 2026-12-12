from pathlib import Path

from langchain_core.runnables import RunnableConfig

from ai_video_agent.agents.video_project_agent import generate_video_project
from ai_video_agent.agents.video_repair_agent import repair_video_project
from ai_video_agent.agents.video_revision_agent import revise_video_project
from ai_video_agent.domain.schemas import VideoState
from ai_video_agent.infrastructure.run_workspace import resolve_run_paths


def begin_project_build(state: VideoState) -> dict[str, object]:
    """配音齐备后，记录即将开始的工程生成阶段。"""
    if state.get("stage") == "FAILED":
        return {}
    if state.get("stage") != "AUDIO_READY" or not all(
        state.get(key) for key in ("video_spec_path", "audio_manifest_path", "audio_paths")
    ):
        return {
            "stage": "FAILED",
            "errors": ["生成有声工程前必须准备好 VideoSpec、音频清单和逐幕 WAV"],
        }
    return {"stage": "BUILDING"}


def build_video_project(
    state: VideoState, config: RunnableConfig
) -> dict[str, object]:
    """调用工程生成Agent，并且完成结果写回统一状态。"""
    if state.get("stage") == "FAILED":
        return {}
    try:
        run_id = state["run_id"]
        if run_id is None:
            raise ValueError("状态中缺少业务 Run ID")
        paths = resolve_run_paths(run_id)
        if Path(str(state["video_spec_path"])) != paths.video_spec:
            raise ValueError("状态中的 video_spec_path 不属于当前任务")
        if state.get("design_path") != str(paths.design) or not paths.design.is_file():
            raise ValueError("缺少当前任务的设计文件")
        if state.get("audio_manifest_path") != str(paths.audio_manifest):
            raise ValueError("状态中的音频清单不属于当前任务")

        summary, _tool_names = generate_video_project(
            run_id=run_id, config=config, validate_output=False
        )
        expected_scene_count = int(state.get("scene_count", 0))
        actual_scene_count = len(summary.scene_ids)
        if actual_scene_count != expected_scene_count:
            raise ValueError(
                "工程场景数量与工作流状态不一致:"
                f"期望{expected_scene_count}, 实际{actual_scene_count}"
            )

        return {
            "stage": "PROJECT_READY",
            "project_path": summary.project_path,
            "timeline_duration_seconds": summary.duration_seconds,
        }

    except Exception as error:
        return {
            "stage": "FAILED",
            "project_path": None,
            "errors": [f"生成视频工程失败:{error}"],
        }


def revise_project(state: VideoState, config: RunnableConfig) -> dict[str, object]:
    if state["stage"] == "FAILED":
        return {}
    try:
        run_id = state["run_id"]
        feedback = state.get("review_feedback")
        if state["stage"] != "REVISING" or not run_id or not feedback:
            raise ValueError("缺少当前任务或审核反馈")
        summary = revise_video_project(
            run_id=run_id, feedback=feedback, config=config, validate_output=False
        )
        return {
            "stage": "PROJECT_READY",
            "project_path": summary.project_path,
            "timeline_duration_seconds": summary.duration_seconds,
        }
    except Exception as error:
        return {"stage": "FAILED", "errors": [f"根据审核反馈修改工程失败：{error}"]}


def repair_project(state: VideoState, config: RunnableConfig) -> dict[str, object]:
    if state["stage"] == "FAILED":
        return {}
    try:
        run_id = state["run_id"]
        diagnostic = state.get("repair_diagnostic_path")
        if state["stage"] != "REPAIRING" or not run_id or not diagnostic:
            raise ValueError("缺少当前任务的技术修复上下文")
        project_path = repair_video_project(run_id=run_id, diagnostic_path=diagnostic, config=config)
    except Exception as error:
        return {"stage": "FAILED", "errors": [f"技术修复失败：{error}"]}
    return {"project_path": project_path}
