"""在独立短命沙箱中渲染工程，取回最终 MP4。"""

from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from httpx import HTTPError
from opensandbox.exceptions import SandboxException

from ai_video_agent.config.settings import load_sandbox_settings
from ai_video_agent.infrastructure.run_workspace import RunPaths
from ai_video_agent.infrastructure.sandbox_review import (
    PROJECT_ROOT,
    collect_project_files,
    upload_project_files,
)
from ai_video_agent.infrastructure.sandbox_runtime import (
    SandboxToolResult,
    create_sandbox,
    project_network_policy,
    run_sandbox_tool,
)

REMOTE_VIDEO = PROJECT_ROOT / "output/final.mp4"
PREPARE_COMMAND = "mkdir -p vendor output && cp /opt/course-assets/gsap.min.js vendor/gsap.min.js"
# HyperFrames 渲染读取自己的浏览器变量。现有镜像通过 Puppeteer 变量提供 Chromium。
RENDER_COMMAND = (
    'HYPERFRAMES_BROWSER_PATH="${HYPERFRAMES_BROWSER_PATH:-${PUPPETEER_EXECUTABLE_PATH:-}}" '
    "hyperframes render --quality draft --fps 30 --strict --output output/final.mp4"
)


@dataclass(frozen=True)
class SandboxRenderResult:
    sandbox_id: str | None
    image: str
    project_path: str
    remote_project_path: str
    uploaded_file_count: int
    tools: tuple[SandboxToolResult, ...]
    render_report_path: str
    output_path: str | None
    network_default_action: str
    destroyed_after_run: bool
    error: str | None
    attempt: int = 1

    @property
    def ok(self) -> bool:
        return self.destroyed_after_run and self.output_path is not None and self.error is None

    def to_dict(self) -> dict[str, object]:
        return {**asdict(self), "ok": self.ok, "repairable": self.repairable}

    @property
    def repairable(self) -> bool:
        return self.destroyed_after_run and any(
            tool.name == "render" and tool.exited_with_error for tool in self.tools
        )


def run_sandbox_render(paths: RunPaths, *, attempt: int = 1) -> SandboxRenderResult:
    settings = load_sandbox_settings()
    sandbox = None
    destroyed = False
    uploaded = 0
    tools: list[SandboxToolResult] = []
    output = None
    error = None
    target = paths.final_video
    try:
        if target.parent.is_symlink() or target.is_symlink():
            raise ValueError("最终视频必须保存在当前任务工程内")
        files = collect_project_files(paths.video_project)
        with TemporaryDirectory(dir=paths.root, prefix=".sandbox-render-") as staging:
            draft = Path(staging) / target.name
            try:
                sandbox = create_sandbox(
                    settings, operation="sandbox-render",
                    network_policy=project_network_policy(settings),
                )
                upload_project_files(sandbox, files)
                uploaded = len(files)
                commands = (
                    ("prepare", PREPARE_COMMAND, settings.command_timeout_seconds),
                    ("render", RENDER_COMMAND, settings.render_timeout_seconds),
                )
                for name, command, timeout in commands:
                    tool = run_sandbox_tool(sandbox, name, command, timeout)
                    tools.append(tool)
                    if tool.exit_code != 0:
                        detail = tool.stderr or tool.stdout or "命令没有返回可读日志"
                        raise RuntimeError(f"沙箱工具 {name} 失败（退出码 {tool.exit_code}）：{detail[-2000:]}")
                with draft.open("w+b") as video:
                    for chunk in sandbox.files.read_bytes_stream(str(REMOTE_VIDEO)):
                        video.write(chunk)
                    video.seek(0)
                    header = video.read(16)
                    if len(header) < 16 or header[4:8] != b"ftyp":
                        raise ValueError("沙箱返回的 final.mp4 为空或缺少 MP4 文件头")
            except (HTTPError, OSError, RuntimeError, SandboxException, ValueError) as exc:
                error = str(exc)
            finally:
                if sandbox is not None:
                    try:
                        sandbox.destroy()
                        destroyed = True
                    except (OSError, RuntimeError, SandboxException) as exc:
                        cleanup_error = f"销毁渲染沙箱失败：{exc}"
                        error = f"{error}\n{cleanup_error}" if error else cleanup_error
            if error is None:
                target.parent.mkdir(exist_ok=True)
                draft.replace(target)
                output = str(target)
    except (OSError, ValueError) as exc:
        error = str(exc)

    return SandboxRenderResult(
        sandbox_id=sandbox.id if sandbox is not None else None,
        image=settings.image,
        project_path=str(paths.video_project),
        remote_project_path=str(PROJECT_ROOT),
        uploaded_file_count=uploaded,
        tools=tuple(tools),
        render_report_path=str(paths.sandbox_render_attempt_report(attempt)),
        output_path=output,
        network_default_action=settings.review_network_policy,
        destroyed_after_run=destroyed,
        error=error,
        attempt=attempt,
    )
