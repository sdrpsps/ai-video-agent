"""生成配音资产，并在所有场景通过检查后发布音频清单。"""

import shutil
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from ai_video_agent.config.settings import load_dashscope_settings
from ai_video_agent.domain.audio_manifest import AudioManifest, AudioScene
from ai_video_agent.domain.schemas import VideoSpec
from ai_video_agent.infrastructure.qwen_tts import QwenTtsClient, measure_wav_duration
from ai_video_agent.infrastructure.run_workspace import RunPaths


def validate_manifest_against_spec(manifest: AudioManifest, spec: VideoSpec) -> None:
    expected = [(scene.scene_id, scene.narration) for scene in spec.scenes]
    actual = [(scene.scene_id, scene.narration) for scene in manifest.scenes]
    if actual != expected:
        raise ValueError("音频清单中的场景或口播与 VideoSpec 不一致")


def load_audio_manifest(paths: RunPaths) -> AudioManifest:
    if paths.audio_root.is_symlink() or paths.audio_manifest.is_symlink():
        raise ValueError("音频清单和目录必须位于当前任务内")
    manifest = AudioManifest.model_validate_json(paths.audio_manifest.read_bytes())
    expected = {Path(scene.audio_path).name for scene in manifest.scenes}
    actual = {path.name for path in paths.audio_root.glob("*.wav")}
    if expected != actual:
        raise ValueError("audio 目录中的 WAV 集合与清单不一致")
    for scene in manifest.scenes:
        audio_path = paths.root / scene.audio_path
        if audio_path.is_symlink() or not audio_path.is_file():
            raise ValueError(f"缺少有效音频文件：{scene.audio_path}")
        duration = measure_wav_duration(audio_path.read_bytes())
        if duration != scene.duration_seconds:
            raise ValueError(f"{scene.scene_id} 的 WAV 时长与清单不一致")
    return manifest


def project_audio_directory(paths: RunPaths) -> Path:
    assets = paths.video_project / "assets"
    audio = assets / "audio"
    if any(path.is_symlink() for path in (paths.video_project, assets, audio)):
        raise ValueError("工程音频目录必须位于当前任务的 video-project 内")
    return audio


def stage_audio_assets_for_project(manifest: AudioManifest, paths: RunPaths) -> None:
    """将本次任务的 WAV 复制到工程内，供 HyperFrames 通过相对路径播放。"""
    target_root = project_audio_directory(paths)
    if target_root.exists() and not target_root.is_dir():
        raise ValueError("工程音频路径不是目录")
    with TemporaryDirectory(dir=paths.root, prefix=".project-audio-") as staging:
        draft = Path(staging) / "audio"
        backup = Path(staging) / "previous"
        draft.mkdir()
        for scene in manifest.scenes:
            source = paths.root / scene.audio_path
            if paths.audio_root.is_symlink() or source.is_symlink() or not source.is_file():
                raise ValueError(f"缺少有效音频文件：{scene.audio_path}")
            shutil.copyfile(source, draft / source.name)
        target_root.parent.mkdir(exist_ok=True)
        if target_root.exists():
            target_root.replace(backup)
        try:
            draft.replace(target_root)
        except OSError:
            if backup.exists():
                backup.replace(target_root)
            raise


def _publish_audio(paths: RunPaths, staged_audio: Path, staged_manifest: Path) -> None:
    # 先撤下完成标记，直到全部 WAV 就位后再发布清单。
    paths.audio_manifest.unlink(missing_ok=True)
    if paths.audio_root.is_symlink() or paths.audio_root.is_file():
        paths.audio_root.unlink()
    elif paths.audio_root.is_dir():
        shutil.rmtree(paths.audio_root)
    staged_audio.replace(paths.audio_root)
    try:
        staged_manifest.replace(paths.audio_manifest)
    except OSError:
        shutil.rmtree(paths.audio_root, ignore_errors=True)
        raise


def generate_scene_audio(
    spec: VideoSpec, paths: RunPaths, *, client: QwenTtsClient | None = None
) -> AudioManifest:
    """逐幕合成，重试时沿用仍与 VideoSpec 一致的完整配音。"""
    if paths.audio_manifest.is_file():
        try:
            existing = load_audio_manifest(paths)
            validate_manifest_against_spec(existing, spec)
        except (OSError, ValueError):
            pass
        else:
            return existing

    with ExitStack() as resources:
        if client is None:
            settings = load_dashscope_settings()
            http = resources.enter_context(httpx.Client())
            client = QwenTtsClient(settings, http)

        staging = Path(resources.enter_context(TemporaryDirectory(dir=paths.root, prefix=".tts-")))
        staged_audio = staging / "audio"
        staged_audio.mkdir()
        scenes: list[AudioScene] = []
        for scene in spec.scenes:
            try:
                result = client.synthesize(scene.narration)
            except (RuntimeError, ValueError) as error:
                raise RuntimeError(f"{scene.scene_id} 配音失败：{error}") from error
            audio_path = staged_audio / f"{scene.scene_id}.wav"
            audio_path.write_bytes(result.audio_bytes)
            scenes.append(
                AudioScene(
                    scene_id=scene.scene_id,
                    narration=scene.narration,
                    audio_path=f"audio/{audio_path.name}",
                    duration_seconds=result.duration_seconds,
                    request_id=result.request_id,
                )
            )

        manifest = AudioManifest(
            scenes=scenes,
            total_duration_seconds=round(sum(scene.duration_seconds for scene in scenes), 3),
        )
        staged_manifest = staging / paths.audio_manifest.name
        staged_manifest.write_text(manifest.model_dump_json(indent=2) + "\n", encoding="utf-8")
        _publish_audio(paths, staged_audio, staged_manifest)
        return manifest
