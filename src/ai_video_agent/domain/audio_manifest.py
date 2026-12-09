"""任务的逐幕配音与实测时长。"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MODEL = "qwen-audio-3.1-tts-plus"
VOICE = "longanlingxin_v3.1"
LANGUAGE = "zh"
AUDIO_FORMAT = "wav"
SAMPLE_RATE = 24_000
SPEED = 1.0
SEED = 0


class AudioScene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scene_id: str = Field(pattern=r"^scene-\d{2}$")
    narration: str = Field(min_length=1)
    audio_path: str = Field(pattern=r"^audio/scene-\d{2}\.wav$")
    duration_seconds: float = Field(gt=0, allow_inf_nan=False)
    request_id: str = Field(min_length=1)


class AudioManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: Literal["aliyun-model-studio"] = "aliyun-model-studio"
    model: Literal["qwen-audio-3.1-tts-plus"] = MODEL
    voice: Literal["longanlingxin_v3.1"] = VOICE
    language: Literal["zh"] = LANGUAGE
    audio_format: Literal["wav"] = AUDIO_FORMAT
    sample_rate: Literal[24000] = SAMPLE_RATE
    speed: Literal[1.0] = SPEED
    seed: Literal[0] = SEED
    total_duration_seconds: float = Field(gt=0, allow_inf_nan=False)
    scenes: list[AudioScene] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def validate_scenes(self):
        for index, scene in enumerate(self.scenes, start=1):
            expected_id = f"scene-{index:02d}"
            if scene.scene_id != expected_id or scene.audio_path != f"audio/{expected_id}.wav":
                raise ValueError(f"音频清单的场景 ID 或路径不匹配，期望 {expected_id}")
        total = round(sum(scene.duration_seconds for scene in self.scenes), 3)
        if abs(total - self.total_duration_seconds) > 0.001:
            raise ValueError("音频清单的总时长与逐幕时长之和不一致")
        return self
