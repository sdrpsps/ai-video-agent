import json
from collections.abc import Mapping
from pathlib import Path

from ai_video_agent.config.settings import PROJECT_ROOT
from ai_video_agent.domain.design_choice import DesignChoiceResponse, resolve_design
from ai_video_agent.domain.schemas import VideoSpec, VideoState
from ai_video_agent.infrastructure.run_workspace import RunPaths, resolve_run_paths

DEFAULT_DESIGN_PATH = PROJECT_ROOT / "data" / "default-design.md"


def _write_if_changed(path: Path, content: str) -> bool:
    """只有文件内容发生变化时，才写入文件。
    返回值：本次是否真的写入。"""

    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False

    path.write_text(content, encoding="utf-8")

    return True


def save_script_artifact(state: VideoState) -> dict[str, object]:
    """是把状态中的最终口播稿保存为具体的Script.md文件"""
    try:
        script_path = resolve_run_paths(state["run_id"]).script
        script = str(state["script"]).strip()
        content = f"# Script\n\n{script}\n"
        changed = _write_if_changed(script_path, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}, {script_path}")
        return {"script_path": str(script_path)}
    except (KeyError, OSError, ValueError) as error:
        return {"stage": "FAILED", "errors": [f"保存script.md失败: {error}"]}


def save_project_state(state: VideoState) -> dict[str, object]:
    """把当前状态保存为便于观察的project-state.json文件。"""
    try:
        state_path = resolve_run_paths(state["run_id"]).state
        snapshot = dict(state)
        snapshot["project_state_path"] = str(state_path)
        content = (
            json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        )

        changed = _write_if_changed(state_path, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}, {state_path}")
        return {"project_state_path": str(state_path)}
    except (KeyError, TypeError, OSError, ValueError) as error:
        return {
            "stage": "FAILED",
            "errors": [*state["errors"], f"保存 project-state.json 失败: {error}"],
        }


def _save_sandbox_report(target: Path, report: dict[str, object]) -> str:
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("沙箱报告必须保存在当前任务目录")
    content = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    _write_if_changed(target, content)
    return str(target)


def save_sandbox_review_report(
    paths: RunPaths, report: dict[str, object], *, attempt: int = 1
) -> str:
    return _save_sandbox_report(paths.sandbox_review_attempt_report(attempt), report)


def save_sandbox_render_report(
    paths: RunPaths, report: dict[str, object], *, attempt: int = 1
) -> str:
    return _save_sandbox_report(paths.sandbox_render_attempt_report(attempt), report)


def save_technical_error_report(
    paths: RunPaths, *, number: int, source: str, message: str, details: Mapping[str, object]
) -> str:
    target = paths.technical_error_report(number)
    if target.is_symlink() or target.parent.is_symlink():
        raise ValueError("技术诊断必须保存在当前任务目录")
    report = json.dumps(dict(details), ensure_ascii=False, indent=2, sort_keys=True)
    content = (
        f"# 技术错误 {number}\n\n来源：{source}\n\n"
        f"## 诊断\n\n{message}\n\n## 检查报告\n\n```json\n{report}\n```\n"
    )
    _write_if_changed(target, content)
    return str(target)


def save_design_artifact(paths: RunPaths, choice: DesignChoiceResponse) -> str:
    """解析完整设计并保存到当前任务目录。"""
    default_markdown = DEFAULT_DESIGN_PATH.read_text(encoding="utf-8")
    markdown = resolve_design(default_markdown, choice)
    changed = _write_if_changed(paths.design, markdown)
    action = "写入" if changed else "内容没有变化，跳过写入"
    print(f"[storage] {action}，{paths.design}")
    return str(paths.design)


def save_video_spec_artifact(
    video_spec: VideoSpec, *, run_id: str | None
) -> dict[str, object]:
    """把结构化输出的VideoSpec保存为后续阶段可以读取的Markdown文件。"""
    try:
        spec_path = resolve_run_paths(run_id).video_spec
        lines = [
            "# Video Spec",
            "",
            "## Basic",
            f"- title: {video_spec.title}",
            f"- aspect_ratio: {video_spec.aspect_ratio}",
            f"- estimated_duration: {video_spec.estimated_duration_seconds}s",
            f"- fps: {video_spec.fps}",
            "",
            "## Scenes",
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
        changed = _write_if_changed(spec_path, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}：{spec_path}")
        return {
            "stage": "SPEC_READY",
            "video_spec_path": str(spec_path),
            "scene_count": len(video_spec.scenes),
        }
    except (OSError, ValueError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"保存 video-spec.md 失败：{error}"],
        }


def save_demo_video_spec(state: VideoState) -> dict[str, object]:
    """生成一个教学版 VideoSpec，不调用模型，也不代表正式规范。"""

    if state.get("stage") == "FAILED":
        return {}

    try:
        spec_path = resolve_run_paths(state["run_id"]).video_spec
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
        changed = _write_if_changed(spec_path, content)
        action = "写入" if changed else "内容没有变化，跳过写入"
        print(f"[storage] {action}：{spec_path}")
        return {
            "stage": "SPEC_READY",
            "video_spec_path": str(spec_path),
        }
    except (KeyError, OSError, ValueError) as error:
        return {
            "stage": "FAILED",
            "errors": [f"保存教学版 video-spec.md 失败：{error}"],
        }
