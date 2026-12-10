"""不调用模型，独立验证 Docker、OpenSandbox Server 和课程镜像。"""

import json

from opensandbox.exceptions import SandboxException

from ai_video_agent.infrastructure.sandbox_runtime import run_sandbox_probe


def main() -> None:
    """运行一次最小短命沙箱生命周期并打印结果。"""

    print("开始沙箱基础设施检查：本命令不会调用模型，也不会上传视频工程。")
    try:
        result = run_sandbox_probe()
    except (OSError, RuntimeError, SandboxException) as error:
        raise SystemExit(f"沙箱基础设施检查失败：{error}") from error

    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    print("沙箱基础设施检查通过，本次短命沙箱已销毁。")


if __name__ == "__main__":
    main()
