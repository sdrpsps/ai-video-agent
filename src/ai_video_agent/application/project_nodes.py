from collections.abc import Mapping
from pathlib import Path

from langchain_core.runnables import RunnableConfig

from ai_video_agent.agents.video_project_agent import generate_video_project
from ai_video_agent.infrastructure.video_project import VIDEO_SPEC_PATH


def begin_project_build(state: Mapping[str, object]) -> dict[str, object]:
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
    state: Mapping[str, object], config: RunnableConfig
) -> dict[str, object]:
    """调用工程生成Agent，并且完成结果写回统一状态。"""
    if state.get("stage") == "FAILED":
        return {}
    try:
        state_spec_path = Path(str(state["video_spec_path"]))
        if state_spec_path.resolve() != VIDEO_SPEC_PATH.resolve():
            raise ValueError("状态中的 video_spec_path 不是当前工作区的VideoSpec")

        summary, _tool_names = generate_video_project(config=config)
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
