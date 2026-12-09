"""调用百炼 Qwen-Audio-TTS，下载并验证逐幕 WAV。"""

import struct
import wave
from dataclasses import dataclass
from io import BytesIO
from urllib.parse import urlsplit

import httpx

from ai_video_agent.config.settings import DashScopeSettings
from ai_video_agent.domain.audio_manifest import (
    AUDIO_FORMAT,
    LANGUAGE,
    MODEL,
    SAMPLE_RATE,
    SEED,
    SPEED,
    VOICE,
)

ENDPOINT_PATH = "/api/v1/services/audio/tts/SpeechSynthesizer"


@dataclass(frozen=True)
class SynthesisResult:
    audio_bytes: bytes
    duration_seconds: float
    request_id: str


def _normalize_wav_header(content: bytes) -> bytes:
    if len(content) < 12 or content[:4] != b"RIFF" or content[8:12] != b"WAVE":
        raise ValueError("配音服务返回的内容不是 RIFF WAV")

    riff_size = struct.unpack_from("<I", content, 4)[0]
    offset = 12
    while offset + 8 <= len(content):
        chunk_id, size = struct.unpack_from("<4sI", content, offset)
        available = len(content) - offset - 8
        if chunk_id == b"data":
            # 百炼还会同时在 RIFF 和 data 块中使用这组占位长度。
            has_placeholder_size = (
                size in {0x7FFFFFFF, 0xFFFFFFFF}
                or (riff_size, size) == (0x7FFFFFBF, 0x7FFFFF9B)
            )
            if size > available and not has_placeholder_size:
                raise ValueError("WAV 音频数据不完整")
            normalized = bytearray(content)
            struct.pack_into("<I", normalized, 4, len(content) - 8)
            if size > available:
                struct.pack_into("<I", normalized, offset + 4, available)
            return bytes(normalized)
        if size > available:
            raise ValueError("WAV 的块长度无效")
        offset += 8 + size + size % 2
    raise ValueError("WAV 缺少 data 音频块")


def measure_wav_duration(content: bytes) -> float:
    """读取 PCM WAV 的全部声明帧，并按实际采样率计算时长。"""
    try:
        with wave.open(BytesIO(content), "rb") as audio:
            rate = audio.getframerate()
            frames = audio.getnframes()
            frame_size = audio.getsampwidth() * audio.getnchannels()
            if rate != SAMPLE_RATE:
                raise ValueError(f"WAV 采样率应为 {SAMPLE_RATE} Hz，实际为 {rate} Hz")
            if not frames or len(audio.readframes(frames)) != frames * frame_size:
                raise ValueError("WAV 没有完整的音频帧")
    except (EOFError, wave.Error) as error:
        raise ValueError("WAV 文件无法读取") from error
    duration = round(frames / rate, 3)
    if duration <= 0:
        raise ValueError("WAV 时长不足 1 毫秒")
    return duration


def _download_url(value: object) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError("配音服务响应缺少音频下载地址")
    url = urlsplit(value)
    default_port = {"http": 80, "https": 443}.get(url.scheme)
    if (
        default_port is None
        or not (url.hostname or "").endswith(".aliyuncs.com")
        or url.username is not None
        or url.password is not None
        or url.port not in (None, default_port)
    ):
        raise ValueError("配音服务返回了不受支持的音频下载地址")
    return value


class QwenTtsClient:
    def __init__(self, settings: DashScopeSettings, http: httpx.Client) -> None:
        self.settings = settings
        self.http = http

    @property
    def endpoint(self) -> str:
        return f"https://{self.settings.workspace_id}.cn-beijing.maas.aliyuncs.com{ENDPOINT_PATH}"

    def synthesize(self, text: str) -> SynthesisResult:
        narration = text.strip()
        if not narration:
            raise ValueError("配音口播不能为空")
        try:
            response = self.http.post(
                self.endpoint,
                headers={"Authorization": f"Bearer {self.settings.api_key}"},
                json={
                    "model": MODEL,
                    "input": {
                        "text": narration,
                        "voice": VOICE,
                        "format": AUDIO_FORMAT,
                        "sample_rate": SAMPLE_RATE,
                        "rate": SPEED,
                        "seed": SEED,
                        "language_hints": [LANGUAGE],
                    },
                },
                timeout=self.settings.request_timeout_seconds,
                follow_redirects=False,
            )
        except httpx.RequestError as error:
            raise RuntimeError(f"连接配音服务失败（{type(error).__name__}）") from error

        try:
            payload = response.json()
        except ValueError as error:
            raise RuntimeError(f"配音服务未返回 JSON（HTTP {response.status_code}）") from error
        if not isinstance(payload, dict):
            raise RuntimeError("配音服务返回了无效的响应")
        request_id = payload.get("request_id")
        output = payload.get("output")
        if not response.is_success or not isinstance(output, dict) or output.get("finish_reason") != "stop":
            code = payload.get("code") or response.status_code
            raise RuntimeError(f"配音请求未完成（code={code}，request_id={request_id or '未知'}）")
        audio = output.get("audio")
        download_url = _download_url(audio.get("url") if isinstance(audio, dict) else None)
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("配音服务响应缺少请求 ID")

        try:
            download = self.http.get(
                download_url,
                timeout=self.settings.download_timeout_seconds,
                follow_redirects=False,
            )
        except httpx.RequestError as error:
            raise RuntimeError(f"下载 WAV 失败（{type(error).__name__}）") from error
        if download.status_code != 200:
            raise RuntimeError(f"下载 WAV 失败（HTTP {download.status_code}）")

        content = _normalize_wav_header(download.content)
        return SynthesisResult(content, measure_wav_duration(content), request_id)
