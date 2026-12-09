"""在工程生成前准备逐幕配音。"""

from ai_video_agent.domain.schemas import VideoState
from ai_video_agent.infrastructure.audio_assets import generate_scene_audio
from ai_video_agent.infrastructure.run_workspace import resolve_run_paths
from ai_video_agent.infrastructure.video_project import load_video_spec


def prepare_audio(state: VideoState) -> dict[str, object]:
    if state["stage"] == "FAILED":
        return {}

    try:
        paths = resolve_run_paths(state["run_id"])
        if state.get("video_spec_path") != str(paths.video_spec):
            raise ValueError("状态中的 VideoSpec 不属于当前任务")
        spec = load_video_spec(paths)
        if len(spec.scenes) != state["scene_count"]:
            raise ValueError("VideoSpec 场景数与工作流状态不一致")
        manifest = generate_scene_audio(spec, paths)
    except (KeyError, OSError, RuntimeError, ValueError) as error:
        return {
            "stage": "FAILED",
            "audio_manifest_path": None,
            "audio_paths": [],
            "errors": [f"生成逐幕配音失败：{error}"],
        }

    print(
        f"[prepare_audio] 已生成 {len(manifest.scenes)} 幕配音，"
        f"实测总时长 {manifest.total_duration_seconds:g} 秒"
    )
    return {
        "stage": "AUDIO_READY",
        "audio_manifest_path": str(paths.audio_manifest),
        "audio_paths": [str(paths.root / scene.audio_path) for scene in manifest.scenes],
    }
