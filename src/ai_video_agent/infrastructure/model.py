from langchain.chat_models import init_chat_model

from ai_video_agent.config.settings import load_model_settings


def create_model():
    """
    创建并返回一个 Anthropic 模型实例。
    该函数会从环境变量中加载模型配置，并使用这些配置创建模型实例。
    """
    settings = load_model_settings()
    model_options = {
        "api_key": settings.api_key,
        "model": settings.model,
        "model_provider": "anthropic",
        "thinking":{"type":"disabled"}
    }
    if settings.base_url:
        model_options["base_url"] = settings.base_url

    return init_chat_model(**model_options)
