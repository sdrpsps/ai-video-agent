from pathlib import Path
from typing import Literal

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


class DashScopeSettings(BaseSettings):
    """百炼北京工作空间的配音服务连接配置。"""

    api_key: str = Field(min_length=1, repr=False)
    workspace_id: str = Field(pattern=r"^[A-Za-z0-9-]{1,63}$")
    request_timeout_seconds: int = Field(default=180, ge=1, le=600)
    download_timeout_seconds: int = Field(default=120, ge=1, le=600)

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="DASHSCOPE_",
        extra="ignore",
        str_strip_whitespace=True,
    )


class SandboxSettings(BaseSettings):
    """OpenSandbox SDK 的连接、资源和生命周期配置。"""

    domain: str = Field(default="127.0.0.1:8080", min_length=1)
    api_key: str = Field(min_length=1, repr=False)
    protocol: str = Field(default="http", pattern=r"^https?$")
    image: str = Field(default="ai-video-hyperframes:1.0.0", min_length=1)
    use_server_proxy: bool = True
    cpu: str = Field(default="2", min_length=1)
    memory: str = Field(default="4Gi", min_length=1)
    request_timeout_seconds: int = Field(default=30, ge=1, le=300)
    ready_timeout_seconds: int = Field(default=120, ge=1, le=600)
    lifetime_seconds: int = Field(default=900, ge=10, le=3600)
    command_timeout_seconds: int = Field(default=60, ge=1, le=300)
    snapshot_timeout_seconds: int = Field(default=180, ge=1, le=600)
    render_timeout_seconds: int = Field(default=600, ge=1, le=1800)
    review_network_policy: Literal["deny", "inherit"] = "inherit"

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        env_prefix="SANDBOX_",
        extra="ignore",
        str_strip_whitespace=True,
    )


def load_sandbox_settings() -> SandboxSettings:
    try:
        return SandboxSettings()
    except ValidationError as error:
        fields = sorted(f"SANDBOX_{str(item['loc'][0]).upper()}" for item in error.errors())
        raise RuntimeError(f"沙箱配置不完整或格式错误，请检查 {'、'.join(fields)}") from error


def load_dashscope_settings() -> DashScopeSettings:
    try:
        return DashScopeSettings()
    except ValidationError as error:
        fields = sorted(f"DASHSCOPE_{str(item['loc'][0]).upper()}" for item in error.errors())
        raise RuntimeError(f"配音服务配置不完整或格式错误，请检查 {'、'.join(fields)}") from error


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
