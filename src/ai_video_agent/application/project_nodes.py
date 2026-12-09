from pathlib import Path

from langchain_core.runnables import RunnableConfig

from ai_video_agent.agents.video_project_agent import generate_video_project
from ai_video_agent.domain.schemas import VideoState
from ai_video_agent.infrastructure.run_workspace import resolve_run_paths


def begin_project_build(state: VideoState) -> dict[str, object]:
    """在长时间Agent创建工程记录的时候， BUILDING阶段。"""
    if state.get("stage") == "FAILED":
        return {}
    if not state.get("video_spec_path"):
        return {
            "stage": "FAILED",
            "errors": ["不能开始生成视频工程:状态中缺少 video_spec_path"],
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

        summary, _tool_names = generate_video_project(run_id=run_id, config=config)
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
        }

    except Exception as error:
        return {
            "stage": "FAILED",
            "project_path": None,
            "errors": [f"生成视频工程失败:{error}"],
        }
