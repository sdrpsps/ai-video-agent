from ai_video_agent.agents.video_project_agent import generate_video_project


def main() -> None:
    """从已有的videoSpec文件中独立生成视频文件，现在还没有进入langchain工作流。"""
    print("=======生成项目中，请等待========")
    summary, tool_names = generate_video_project()
    print("==============================")
    print(f"工程路径:{summary.project_path}")
    print(f"场景:{', '.join(summary.scene_ids)}")
    print(f"总时长:{summary.duration_seconds} 秒")
    print(f"工具调用:{', '.join(tool_names)}")
