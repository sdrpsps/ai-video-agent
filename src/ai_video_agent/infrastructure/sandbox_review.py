"""上传当前任务的工程，在短命沙箱中生成并下载审核截图。"""

from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from time import monotonic

from opensandbox.exceptions import SandboxException
from opensandbox.models.execd import RunCommandOpts
from opensandbox.models.filesystem import DirectoryListEntry, WriteEntry
from opensandbox.models.sandboxes import NetworkPolicy
from opensandbox.sync.sandbox import SandboxSync

from ai_video_agent.config.settings import load_sandbox_settings
from ai_video_agent.infrastructure.run_workspace import RunPaths
from ai_video_agent.infrastructure.sandbox_runtime import (
    SANDBOX_WORKING_DIRECTORY,
    create_sandbox,
)

PROJECT_ROOT = PurePosixPath(SANDBOX_WORKING_DIRECTORY)
REVIEW_ROOT = PurePosixPath("/workspace/review")
GSAP_PATH = "vendor/gsap.min.js"
SNAPSHOT_COUNT = 4
ROOT_UPLOAD_FILES = (
    ".gitignore",
    "build-report.md",
    "hyperframes.json",
    "index.html",
    "index.motion.json",
    "meta.json",
    "package.json",
)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class SandboxToolResult:
    name: str
    command: str
    timeout_seconds: int
    duration_seconds: float
    exit_code: int | None
    stdout: str
    stderr: str


@dataclass(frozen=True)
class SandboxReviewResult:
    sandbox_id: str | None
    image: str
    project_path: str
    remote_project_path: str
    uploaded_file_count: int
    tools: tuple[SandboxToolResult, ...]
    review_report_path: str
    snapshot_paths: tuple[str, ...]
    preview_vendor_path: str | None
    network_default_action: str
    destroyed_after_run: bool
    error: str | None

    @property
    def ok(self) -> bool:
        return (
            self.error is None
            and self.destroyed_after_run
            and len(self.snapshot_paths) == SNAPSHOT_COUNT
            and self.preview_vendor_path is not None
        )

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "ok": self.ok}


def collect_project_files(project_root: Path) -> list[WriteEntry]:
    """收集白名单文件，目录和文件都必须位于当前工程内。"""
    compositions = project_root / "compositions"
    assets = project_root / "assets"
    audio = assets / "audio"
    for directory in (project_root, compositions, assets, audio):
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"无效的工程目录：{directory.name}")

    candidates = [project_root / name for name in ROOT_UPLOAD_FILES]
    candidates.extend(compositions.glob("*.html"))
    candidates.extend(compositions.glob("*.motion.json"))
    candidates.extend(audio.glob("*.wav"))
    entries = []
    for path in sorted(candidates):
        if path.is_symlink():
            raise ValueError(f"工程文件不能是符号链接：{path.name}")
        if path.is_file():
            relative = path.relative_to(project_root).as_posix()
            entries.append(WriteEntry(path=str(PROJECT_ROOT / relative), data=path.read_bytes(), mode=644))
    if not entries:
        raise ValueError("视频工程中没有可上传文件")
    return entries


def _run_tool(
    sandbox: SandboxSync, name: str, command: str, timeout_seconds: int
) -> SandboxToolResult:
    started = monotonic()
    execution = sandbox.commands.run(
        command,
        opts=RunCommandOpts(
            working_directory=str(PROJECT_ROOT),
            timeout=timedelta(seconds=timeout_seconds),
        ),
    )
    return SandboxToolResult(
        name=name,
        command=command,
        timeout_seconds=timeout_seconds,
        duration_seconds=round(monotonic() - started, 3),
        exit_code=execution.exit_code,
        stdout=execution.text,
        stderr="\n".join(message.text.rstrip("\r\n") for message in execution.logs.stderr),
    )


def _download_artifacts(
    sandbox: SandboxSync, paths: RunPaths
) -> tuple[str, tuple[str, ...]]:
    entries = sandbox.files.list_directory(DirectoryListEntry(path=str(REVIEW_ROOT), depth=2))
    frames = sorted(
        {
            PurePosixPath(entry.path)
            for entry in entries
            if PurePosixPath(entry.path).is_relative_to(REVIEW_ROOT)
            and ".." not in PurePosixPath(entry.path).parts
            and PurePosixPath(entry.path).suffix.lower() == ".png"
        }
    )
    if len(frames) != SNAPSHOT_COUNT:
        raise RuntimeError(f"预期 {SNAPSHOT_COUNT} 张 PNG，实际得到 {len(frames)} 张")

    vendor = paths.video_project / GSAP_PATH
    for directory in (paths.review_root, vendor.parent):
        if directory.is_symlink():
            raise ValueError(f"审核输出目录不能是符号链接：{directory.name}")

    published_frames = tuple(
        paths.review_root / f"frame-{index:02d}.png"
        for index in range(1, SNAPSHOT_COUNT + 1)
    )
    with TemporaryDirectory(dir=paths.root, prefix=".sandbox-review-") as staging:
        staged_root = Path(staging)
        for remote, local in zip(frames, published_frames, strict=True):
            png = sandbox.files.read_bytes(str(remote))
            if not png.startswith(PNG_SIGNATURE):
                raise RuntimeError(f"截图不是有效的 PNG：{remote.name}")
            (staged_root / local.name).write_bytes(png)
        gsap = sandbox.files.read_bytes(str(PROJECT_ROOT / GSAP_PATH))
        if not gsap:
            raise RuntimeError("沙箱返回的 GSAP 资产为空")
        (staged_root / vendor.name).write_bytes(gsap)

        paths.review_root.mkdir(exist_ok=True)
        vendor.parent.mkdir(exist_ok=True)
        for local in (*published_frames, vendor):
            (staged_root / local.name).replace(local)
    return str(vendor), tuple(map(str, published_frames))


def run_sandbox_review(paths: RunPaths) -> SandboxReviewResult:
    settings = load_sandbox_settings()
    sandbox = None
    error = None
    destroyed = False
    uploaded = 0
    tool_results: list[SandboxToolResult] = []
    vendor = None
    snapshots: tuple[str, ...] = ()
    network_policy = (
        NetworkPolicy(defaultAction="deny", egress=[])
        if settings.review_network_policy == "deny"
        else None
    )
    try:
        files = collect_project_files(paths.video_project)
        sandbox = create_sandbox(settings, operation="sandbox-review", network_policy=network_policy)
        directories = (PROJECT_ROOT / "compositions", PROJECT_ROOT / "assets", PROJECT_ROOT / "assets/audio")
        sandbox.files.create_directories([WriteEntry(path=str(path), mode=755) for path in directories])
        sandbox.files.write_files(files)
        uploaded = len(files)
        commands = (
            (
                "prepare",
                "mkdir -p vendor /workspace/review && cp /opt/course-assets/gsap.min.js vendor/gsap.min.js",
                settings.command_timeout_seconds,
            ),
            (
                "snapshot",
                f"hyperframes snapshot --frames {SNAPSHOT_COUNT} --output {REVIEW_ROOT}",
                settings.snapshot_timeout_seconds,
            ),
        )
        for name, command, timeout in commands:
            tool = _run_tool(sandbox, name, command, timeout)
            tool_results.append(tool)
            if tool.exit_code != 0:
                detail = tool.stderr or tool.stdout or "命令没有返回可读日志"
                raise RuntimeError(f"沙箱工具 {name} 失败（退出码 {tool.exit_code}）：{detail[:2000]}")
        vendor, snapshots = _download_artifacts(sandbox, paths)
    except (OSError, RuntimeError, SandboxException, ValueError) as exc:
        error = str(exc)
    finally:
        if sandbox is not None:
            try:
                sandbox.destroy()
                destroyed = True
            except (OSError, RuntimeError, SandboxException) as exc:
                cleanup_error = f"销毁沙箱失败：{exc}"
                error = f"{error}\n{cleanup_error}" if error else cleanup_error

    return SandboxReviewResult(
        sandbox_id=sandbox.id if sandbox is not None else None,
        image=settings.image,
        project_path=str(paths.video_project),
        remote_project_path=str(PROJECT_ROOT),
        uploaded_file_count=uploaded,
        tools=tuple(tool_results),
        review_report_path=str(paths.sandbox_review_report),
        snapshot_paths=snapshots,
        preview_vendor_path=vendor,
        network_default_action=settings.review_network_policy,
        destroyed_after_run=destroyed,
        error=error,
    )
