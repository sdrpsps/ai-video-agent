import json
from collections.abc import Mapping
from pathlib import Path

from ai_video_agent.domain.schemas import VideoSpec

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE_ROOT = PROJECT_ROOT / "workspace"
SCRIPT_PATH = WORKSPACE_ROOT / "script.md"
STATE_PATH = WORKSPACE_ROOT / "project-state.json"

VIDEO_SPEC_PATH = WORKSPACE_ROOT / "video-spec.md" 
PROJECT_PATH = WORKSPACE_ROOT / "video-project"
PREVIEW_PATH = PROJECT_PATH / "output" / "preview.txt"

def _write_if_changed(path: Path, content: str) -> bool:
    """只有文件内容发生变化时，才写入文件。
    返回值：本次是否真的写入。"""

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False

    path.write_text(content, encoding="utf-8")

    return True

def save_script_artifact(state: Mapping[str, object]) -> dict[str, object]:
    """是把状态中的最终口播稿保存为具体的Script.md文件"""
    try:
        script = str(state["script"]).strip();
        content = f"# Script\n\n{script}\n"
        changed = _write_if_changed(SCRIPT_PATH, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}, {SCRIPT_PATH}")
        return {"script_path": str(SCRIPT_PATH)}
    except (KeyError, OSError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"保存script.md失败: {error}"]
        } 

def save_project_state(state: Mapping[str, object]) -> dict[str, object]:
    """把当前状态保存为便于观察的project-state.json文件。"""
    try:
        snapshot = dict(state)
        snapshot["project_state_path"] = str(STATE_PATH)
        content = json.dumps(
            snapshot,
            ensure_ascii=False,
            indent=2,
            sort_keys=True
        ) + "\n"

        changed = _write_if_changed(STATE_PATH, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}, {STATE_PATH}")
        return {"project_state_path": str(STATE_PATH)}
    except (TypeError, OSError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"保存 project-state.json 失败: {error}"]
        }

def save_video_spec_artifact(video_spec: VideoSpec) -> dict[str, object]:
    """把结构化输出的VideoSpec保存为后续阶段可以读取的Markdown文件。"""
    try:
        lines = [
            "# Video Spec",
            "",
            "## Basic",
            f"- title: {video_spec.title}",
            f"- aspect_ratio: {video_spec.aspect_ratio}",
            f"- estimated_duration: {video_spec.estimated_duration_seconds}s",
            f"- fps: {video_spec.fps}",
            "",
            "## Scenes"
        ]

        for scene in video_spec.scenes:
            lines.extend(
                [
                    f"### {scene.scene_id}",
                    f"- scene_id:{scene.scene_id}",
                    f"- narration:{scene.narration}",
                    f"- visual_intent:{scene.visual_intent}",
                    f"- text_elements:{'、'.join(scene.text_elements)}",
                    f"- animation:{scene.animation}",
                    f"- duration:{scene.duration_seconds}s",
                    "",
                ]
            )

        content = "\n".join(lines).rstrip() + "\n"
        changed = _write_if_changed(VIDEO_SPEC_PATH, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}：{VIDEO_SPEC_PATH}")
        return {
            "stage": "SPEC_READY",
            "video_spec_path": str(VIDEO_SPEC_PATH),
            "scene_count": len(video_spec.scenes)
        }
    except (KeyError, OSError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"保存 video-spec.md 失败：{error}"],
        }

def save_demo_video_spec(state: Mapping[str, object]) -> dict[str, object]:
    """生成一个教学版 VideoSpec，不调用模型，也不代表正式规范。"""

    if state.get("stage") == "FAILED":
        return {}

    try:
        content = (
            "# Video Spec\n\n"
            "## Basic\n"
            "- aspect_ratio: 9:16\n"
            "- estimated_duration: 30s\n\n"
            "## Scenes\n"
            "- scene_id: scene-01\n"
            f"  narration: {state['script']}\n"
            "  visual_intent: 用简单文字和图形解释主题\n"
            "  duration: 30s\n"
        )
        changed = _write_if_changed(VIDEO_SPEC_PATH, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}：{VIDEO_SPEC_PATH}")
        return {
            "stage": "SPEC_READY",
            "video_spec_path": str(VIDEO_SPEC_PATH),
        }
    except (KeyError, OSError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"保存教学版 video-spec.md 失败：{error}"],
        }


def build_demo_project(state: Mapping[str, object]) -> dict[str, object]:
    """创建一个视频工程占位目录，不调用 HyperFrames"""

    if state.get("stage") == "FAILED":
        return {}

    try:
        readme = (
            "# Demo Video Project\n\n"
            "这是本节创建的工程占位目录，不是真实 HyperFrames 工程。\n"
        )
        changed = _write_if_changed(PROJECT_PATH / "README.md", readme)
        action = "创建" if changed else "已存在，跳过创建"
        print(f"[storage] {action}工程占位目录：{PROJECT_PATH}")
        return {
            "stage": "BUILDING",
            "project_path": str(PROJECT_PATH),
        }
    except OSError as error:
        return {
            "stage": "FAILED",
            "errors": [f"创建工程占位目录失败：{error}"],
        }


def render_demo(state: Mapping[str, object]) -> dict[str, object]:
    """创建文本预览占位文件，模拟渲染完成后的输出路径。"""

    if state.get("stage") == "FAILED":
        return {}

    try:
        content = (
            "本文件是本节的渲染占位产物，不是真实视频。\n"
            f"VideoSpec：{state.get('video_spec_path')}\n"
        )
        changed = _write_if_changed(PREVIEW_PATH, content)
        action = "写入" if changed else "内容未变化，跳过写入"
        print(f"[storage] {action}渲染预览：{PREVIEW_PATH}")
        return {
            "stage": "RENDERING",
            "output_path": str(PREVIEW_PATH),
        }
    except OSError as error:
        return {
            "stage": "FAILED",
            "errors": [f"创建渲染预览失败：{error}"],
        }
