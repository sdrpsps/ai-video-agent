from pathlib import Path

from pydantic import AnyHttpUrl, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class OpenAISettings(BaseSettings):
    api_key: str = Field(min_length=1, repr=False)
    model: str = Field(min_length=1)
    base_url: str | None = None

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="OPENAI_",
        extra="ignore",
        str_strip_whitespace=True,
    )


class AgentServerSettings(BaseSettings):
    url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:2024")
    graph_id: str = Field(default="video_workflow", min_length=1)
    timeout_seconds: int = Field(default=1800, ge=1, le=7200)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="AGENT_SERVER_",
        extra="ignore",
        str_strip_whitespace=True,
    )


def load_model_settings() -> OpenAISettings:
    try:
        return OpenAISettings()
    except ValidationError as error:
        variable_names = {
            f"OPENAI_{str(item['loc'][0]).upper()}"
            for item in error.errors()
            if item["loc"]
        }
        variable_text = ", ".join(sorted(variable_names))
        raise RuntimeError(
            f"模型配置不完整或格式错误，请检查 .env 中的 {variable_text}。"
        ) from error
