from pathlib import Path

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]

class AnthropicSettings(BaseSettings):
    api_key: str = Field(min_length=1, repr=False)
    model: str = Field(min_length=1)
    base_url: str | None = None

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="ANTHROPIC_",
        extra="ignore",
        str_strip_whitespace=True
    )

def load_model_settings() -> AnthropicSettings:
    try:

        return AnthropicSettings()
    except ValidationError as error:
        variable_names = {
            f"ANTHROPIC_{str(item['loc'][0]).upper()}"
            for item in error.errors()
            if item["loc"]
        }
        variable_text = ", ".join(sorted(variable_names))
        raise RuntimeError(
            f"模型配置不完整或格式错误，请检查: {variable_text}. "
            f"请确保在 .env 文件中正确设置了这些环境变量，并且它们的值符合预期的格式。"
        ) from error