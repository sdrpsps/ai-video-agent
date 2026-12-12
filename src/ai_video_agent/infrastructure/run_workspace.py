import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from ai_video_agent.config.settings import PROJECT_ROOT

RUNS_ROOT = PROJECT_ROOT / "var" / "runs"
VIDEO_PROJECT_SKILL_SOURCE = (
    PROJECT_ROOT / "workspace" / "skills" / "video-project" / "SKILL.md"
)
RUN_ID_PATTERN = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True)
class RunPaths:
    root: Path
    script: Path
    state: Path
    design: Path
    video_spec: Path
    audio_root: Path
    audio_manifest: Path
    video_project: Path
    review_root: Path
    sandbox_review_report: Path
    sandbox_render_report: Path
    final_video: Path
    video_project_skill: Path

    def sandbox_review_attempt_report(self, attempt: int) -> Path:
        return self.sandbox_review_report.with_name(f"sandbox-review-attempt-{attempt}.json")

    def sandbox_render_attempt_report(self, attempt: int) -> Path:
        return self.sandbox_render_report.with_name(f"sandbox-render-attempt-{attempt}.json")

    def technical_error_report(self, number: int) -> Path:
        return self.sandbox_render_report.with_name(f"technical-error-{number}.md")


def resolve_run_paths(run_id: str | None) -> RunPaths:
    """根据业务 Run ID 定位本次任务的输入和产物。"""
    if run_id is None or not RUN_ID_PATTERN.fullmatch(run_id):
        raise ValueError("非法的业务 Run ID")

    root = RUNS_ROOT / run_id
    if root.is_symlink():
        raise ValueError("业务运行目录不能是符号链接")

    video_project = root / "video-project"
    return RunPaths(
        root=root,
        script=root / "script.md",
        state=root / "project-state.json",
        design=root / "design.md",
        video_spec=root / "video-spec.md",
        audio_root=root / "audio",
        audio_manifest=root / "audio-manifest.json",
        video_project=video_project,
        review_root=root / "review",
        sandbox_review_report=root / "reports" / "sandbox-review.json",
        sandbox_render_report=root / "reports" / "sandbox-render.json",
        final_video=video_project / "output" / "final.mp4",
        video_project_skill=root / "skills" / "video-project" / "SKILL.md",
    )


def copy_video_project_skill(paths: RunPaths) -> None:
    """同步工程生成规则，使旧任务也能按当前的音画契约重建。"""
    skill = paths.video_project_skill
    if any(path.is_symlink() for path in (skill, skill.parent, skill.parent.parent)):
        raise ValueError("工程 Skill 必须位于当前任务内")
    skill.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(VIDEO_PROJECT_SKILL_SOURCE, skill)


def prepare_run_workspace() -> str:
    """创建独立目录并复制工程 Skill，返回新任务的业务 Run ID。"""
    run_id = uuid4().hex
    paths = resolve_run_paths(run_id)
    paths.root.mkdir(parents=True, exist_ok=False)
    try:
        copy_video_project_skill(paths)
    except OSError:
        shutil.rmtree(paths.root, ignore_errors=True)
        raise
    return run_id
