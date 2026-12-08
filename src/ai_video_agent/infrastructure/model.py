from langchain_openai import ChatOpenAI

from ai_video_agent.config.settings import load_model_settings


def create_model() -> ChatOpenAI:
    settings = load_model_settings()
    return ChatOpenAI(
        api_key=settings.api_key,
        model=settings.model,
        base_url=settings.base_url or None,
        reasoning_effort="none",
        use_responses_api=False,
    )
