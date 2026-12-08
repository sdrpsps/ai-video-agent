import argparse

from ai_video_agent.agents.video_project_agent import generate_video_project


def main() -> None:
    """从指定任务的 VideoSpec 独立重建视频工程。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True, help="已有任务的业务 Run ID")
    args = parser.parse_args()

    print("=======生成项目中，请等待========")
    try:
        summary, tool_names = generate_video_project(run_id=args.run_id)
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"生成视频工程失败：{error}") from None
    print("==============================")
    print(f"工程路径:{summary.project_path}")
    print(f"场景:{', '.join(summary.scene_ids)}")
    print(f"总时长:{summary.duration_seconds} 秒")
    print(f"工具调用:{', '.join(tool_names)}")
