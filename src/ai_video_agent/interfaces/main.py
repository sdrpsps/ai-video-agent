from pydantic import ValidationError

from ai_video_agent.application.workflow import build_demo_graph
from ai_video_agent.domain.schemas import VideoRequest

SYSTEM_PROMPT = """
你是一个课程助教，回答要简洁准确，严格遵守用户的输出要求。
当用户要求了解课程项目说明时，使用read_course_note工具，不要凭记忆回答。
当用户要求统计关键词的时候。使用count_course_keyword工具
""".strip()

def main() -> None:
    """运行最小状态图Demo"""

    # 用户输入的口播稿内容现在放入到了raw_request.script中
    # 这里默认已经经过了前端的输入验证，把内容放入到了raw_request
    raw_request = {
        "script": (
            "一个可靠的Agent工作流，不是让模型一次完成所有事情。"
            "第一，状态记录任务走到了哪里。"
            "第二，文件保存可以交给下一阶段的正式产物。"
            "第三，确定性程序负责检查结果是否真的合格。"
        ),
        "design_source": "default",
    }

    try:
        request = VideoRequest.model_validate(raw_request)
    except ValidationError as error:
        print("输入验证失败:")
        for err in error.errors():
            print(f"字段: {err['loc'][0]}, 错误: {err['msg']}")
        raise SystemExit(1) from None

    graph = build_demo_graph()

    print("输入校验通过")
    print(f"口播稿字符：{len(request.script)}")
    print(f"设计来源：{request.design_source}")

    result = graph.invoke(request.model_dump())
    print("========================================")
    print(result.keys())
    print(f"最终状态：{result['stage']}")
    print(f"业务 Run ID：{result['run_id']}")
    print(f"脚本路径：{result['script_path']}")
    print(f"状态路径：{result['project_state_path']}")
    print(f"VideoSpec路径：{result['video_spec_path']}")
    print(f"视频幕数：{result['scene_count']}")
    print(f"工程路径：{result['project_path']}")
    print(f"输出路径：{result['output_path']}")
    if result["stage"] == "FAILED":
        for error in result["errors"]:
            print(f"- {error}")
        raise SystemExit(1)
