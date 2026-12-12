"""创建、探测并销毁一个最小 OpenSandbox 短命沙箱。"""

from dataclasses import asdict, dataclass
from datetime import timedelta
from time import monotonic

from opensandbox.config import ConnectionConfigSync
from opensandbox.models.execd import RunCommandOpts
from opensandbox.models.sandboxes import NetworkPolicy
from opensandbox.sync.sandbox import SandboxSync

from ai_video_agent.config.settings import SandboxSettings, load_sandbox_settings

SANDBOX_WORKING_DIRECTORY = "/workspace/video-project"
SANDBOX_PROBE_COMMAND = "node /opt/course/bin/sandbox-probe.mjs"


@dataclass(frozen=True)
class SandboxToolResult:
    name: str
    command: str
    timeout_seconds: int
    duration_seconds: float
    exit_code: int | None
    stdout: str
    stderr: str

    @property
    def exited_with_error(self) -> bool:
        # 124 及以上包含超时、命令不可用和信号退出。
        return self.exit_code is not None and 0 < self.exit_code < 124


def run_sandbox_tool(
    sandbox: SandboxSync, name: str, command: str, timeout_seconds: int
) -> SandboxToolResult:
    started = monotonic()
    execution = sandbox.commands.run(
        command,
        opts=RunCommandOpts(
            working_directory=SANDBOX_WORKING_DIRECTORY,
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


def project_network_policy(settings: SandboxSettings) -> NetworkPolicy | None:
    if settings.review_network_policy == "deny":
        return NetworkPolicy(defaultAction="deny", egress=[])
    return None


@dataclass(frozen=True)
class SandboxProbeResult:
    """一次最小生命周期的可观察结果。"""

    sandbox_id: str
    image: str
    command: str
    exit_code: int
    stdout: str
    stderr: str
    destroyed_after_run: bool = True

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def create_sandbox(
    settings: SandboxSettings,
    *,
    operation: str,
    network_policy: NetworkPolicy | None = None,
) -> SandboxSync:
    connection = ConnectionConfigSync(
        api_key=settings.api_key,
        domain=settings.domain,
        protocol=settings.protocol,
        request_timeout=timedelta(seconds=settings.request_timeout_seconds),
        use_server_proxy=settings.use_server_proxy,
    )

    return SandboxSync.create(
        settings.image,
        connection_config=connection,
        timeout=timedelta(seconds=settings.lifetime_seconds),
        ready_timeout=timedelta(seconds=settings.ready_timeout_seconds),
        resource={"cpu": settings.cpu, "memory": settings.memory},
        network_policy=network_policy,
        metadata={
            "project": "ai-video-agent",
            "operation": operation,
        },
    )


def run_sandbox_probe() -> SandboxProbeResult:
    """执行创建、固定命令和销毁，不上传业务工程。"""

    settings = load_sandbox_settings()
    sandbox = create_sandbox(settings, operation="sandbox-probe")
    try:
        tool = run_sandbox_tool(sandbox, "probe", SANDBOX_PROBE_COMMAND, settings.command_timeout_seconds)
        if tool.exit_code != 0:
            detail = tool.stderr or tool.stdout or "命令没有返回可读日志"
            raise RuntimeError(f"沙箱探测失败（exit_code={tool.exit_code}）：{detail}")

        return SandboxProbeResult(
            sandbox_id=sandbox.id,
            image=settings.image,
            command=SANDBOX_PROBE_COMMAND,
            exit_code=tool.exit_code,
            stdout=tool.stdout,
            stderr=tool.stderr,
        )
    finally:
        sandbox.destroy()
