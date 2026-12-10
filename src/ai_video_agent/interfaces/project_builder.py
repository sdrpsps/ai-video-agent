import argparse

from ai_video_agent.agents.video_project_agent import generate_video_project
from ai_video_agent.config.settings import load_sandbox_settings
from ai_video_agent.infrastructure.audio_assets import generate_scene_audio
from ai_video_agent.infrastructure.run_workspace import resolve_run_paths
from ai_video_agent.infrastructure.sandbox_review import run_sandbox_review
from ai_video_agent.infrastructure.storage import save_sandbox_review_report
from ai_video_agent.infrastructure.video_project import load_video_spec


def main() -> None:
    """从指定任务的 VideoSpec 重建工程并准备审核产物。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-id", required=True, help="已有任务的业务 Run ID")
    args = parser.parse_args()

    print("=======生成项目中，请等待========")
    try:
        paths = resolve_run_paths(args.run_id)
        load_sandbox_settings()
        if not paths.audio_manifest.exists() and not paths.audio_manifest.is_symlink():
            generate_scene_audio(load_video_spec(paths), paths)
        summary, tool_names = generate_video_project(run_id=args.run_id)
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"生成视频工程失败：{error}") from None
    print("==============================")
    print(f"工程路径:{summary.project_path}")
    print(f"场景:{', '.join(summary.scene_ids)}")
    print(f"总时长:{summary.duration_seconds:g} 秒")
    print(f"工具调用:{', '.join(tool_names)}")

    try:
        review = run_sandbox_review(paths)
        report_path = save_sandbox_review_report(paths, review.to_dict())
    except (OSError, RuntimeError, ValueError) as error:
        raise SystemExit(f"沙箱工程审核失败：{error}") from None
    print(f"沙箱审核报告：{report_path}")
    if not review.ok:
        raise SystemExit(f"沙箱工程审核失败：{review.error or '审核产物不完整'}")
    for path in review.snapshot_paths:
        print(f"审核截图：{path}")
