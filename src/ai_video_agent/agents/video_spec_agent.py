from deepagents import create_deep_agent
from langchain.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from ai_video_agent.domain.schemas import VideoSpec
from ai_video_agent.infrastructure.model import create_model
from ai_video_agent.infrastructure.storage import save_video_spec_artifact

SYSTEM_PROMPT = """
你负责把用户已经确认的中文口播稿，规划成知识短视频场景。
要求:
1.按语义拆成1~6个连续场景，不按固定字数机械拆分。
2.如果原文包含"第一、第二、第三"等并列结构，每一项单独成幕。
3.narration保留对应的原始口播，不增加原文没有的事实。
4.每幕只设置一个主要视觉意图和一种简单动画。
5.scene_id从scene-01开始连续编号。
6.只返回规定的结构化结果，不创建视频工程

这次任务的口播稿会直接放到用户消息当中，当前阶段不读取文件，也不写文件。
"""

def create_video_spec_agent():
    """创建返回VideoSpec结构的Deep Agent。"""

    # register_harness_profile(
    #     "anthropic",
    #     HarnessProfile(
    #         excluded_middleware=frozenset(
    #             {"AnthropicPromptCachingMiddleware"}
    #         )
    #     )
    # )

    return create_deep_agent(
        model=create_model(),
        system_prompt=SYSTEM_PROMPT,
        response_format=VideoSpec
    )

def generate_video_spec(
    state:dict[str, object],
    config: RunnableConfig,
) -> dict[str, object]:
    """根据状态中的口播稿，生成并保存真实的videoSpec。"""
    if state.get("stage") == "FAILED":
        return {}

    try:
        script = str(state["script"]).strip()
        agent = create_video_spec_agent()
        result = agent.invoke(
            {
                "messages":[
                    HumanMessage(
                        content=(
                            "请根据下面的最终口播稿生成videoSpec"
                            "不要改写事实，也不要添加原文没有的观点。\n\n"
                            f"{script}"
                        )
                    )
                ]
            },
            config=config
        )

        video_spec=result["structured_response"]
        print(
            "[video_spec] 结构化结果"
            f"{len(video_spec.scenes)}幕，"
            f"预计{video_spec.estimated_duration_second}秒"
        )
        return save_video_spec_artifact(video_spec)
    except (KeyError, OSError, RuntimeError, ValueError) as error:
        return {
            "stage":"FAILED",
            "errors":[f"生成 VideoSpec 失败:{error}"]
        }