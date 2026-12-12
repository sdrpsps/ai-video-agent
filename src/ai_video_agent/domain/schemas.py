from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ai_video_agent.domain.video_review import ReviewDecision

MAX_REPAIR_COUNT = 2
RepairSource = Literal["validation", "sandbox_review", "sandbox_render"]
RepairTarget = Literal["sandbox_review", "sandbox_render"]

Stage = Literal[
    "RECEIVED",
    "WAITING_FOR_DESIGN",
    "DESIGN_READY",
    "SPEC_READY",
    "AUDIO_READY",
    "BUILDING",
    "PROJECT_READY",
    "VALIDATING",
    "VALIDATION_FAILED",
    "REVIEWING",
    "REVIEW_FAILED",
    "REVIEW_READY",
    "WAITING_FOR_REVIEW",
    "REVISING",
    "APPROVED",
    "RENDERING",
    "RENDER_FAILED",
    "REPAIRING",
    "RENDERING_RETRY",
    "COMPLETED",
    "FAILED",
]


class VideoState(TypedDict):
    """视频工作流状态"""

    thread_id: str | None
    run_id: str | None
    script: str
    script_path: str | None
    project_state_path: str | None
    design_source: Literal["pending", "default", "custom"]
    custom_design_markdown: str | None
    design_path: str | None
    video_spec_path: str | None
    audio_manifest_path: str | None
    audio_paths: list[str]
    project_path: str | None
    timeline_duration_seconds: float
    sandbox_review_report_path: str | None
    sandbox_review_report_paths: list[str]
    review_snapshot_paths: list[str]
    preview_vendor_path: str | None
    review_decision: ReviewDecision | Literal["pending"]
    review_feedback: str | None
    review_count: int
    sandbox_render_report_path: str | None
    sandbox_render_report_paths: list[str]
    technical_error_paths: list[str]
    repair_diagnostic_path: str | None
    repair_source: RepairSource | None
    repair_resume_target: RepairTarget
    repair_count: int
    review_attempt: int
    render_attempt: int
    output_path: str | None
    stage: Stage
    scene_count: int
    errors: list[str]


class CourseReview(BaseModel):
    summary: str = Field(description="课程项目概括")
    keyword: str = Field(description="统计的关键词")
    keyword_count: int = Field(ge=0, description="关键词出现次数")


class ScriptInput(BaseModel):
    """视频工作流共用的口播稿输入。"""

    script: str = Field(min_length=1, max_length=20_000, description="视频脚本内容")

    @field_validator("script")
    @classmethod
    def strip_and_reject_blank(cls, value: str) -> str:
        """去除字符串首尾空白并拒绝空字符串"""
        value = value.strip()
        if not value:
            raise ValueError("口播稿不能只有空白字符")
        return value


class VideoRequest(ScriptInput):
    """包含已确定设计来源的视频请求。"""

    design_source: Literal["default", "custom"] = Field(
        default="default",
        description="视频设计来源，'default'表示使用默认设计，'custom'表示使用自定义设计",
    )


class VideoWorkflowInput(ScriptInput):
    """首次运行的公开输入。"""

    model_config = ConfigDict(extra="forbid")


class DesignChoiceOption(BaseModel):
    value: Literal["default", "custom"]
    label: str
    description: str


class DesignInterruptPayload(BaseModel):
    kind: Literal["design_choice"] = "design_choice"
    version: Literal[1] = 1
    question: str
    options: list[DesignChoiceOption] = Field(min_length=2, max_length=2)
    instruction: str
    response_schema: dict[str, object] | None = None


class VideoScene(BaseModel):
    scene_id: str = Field(pattern=r"^scene-\d{2}$", description="从scene-01开始编号。")
    narration: str = Field(
        min_length=1, description="这一幕所对应的原始口播稿内容，不要增加新事实。"
    )
    visual_intent: str = Field(min_length=1, description="这一幕希望画面表达的核心意思")
    text_elements: list[str] = Field(
        min_length=1, max_length=4, description="画面中出现的简短文字。"
    )
    animation: str = Field(min_length=1, description="简单可实现的动画。")
    duration_seconds: int = Field(
        ge=2, le=20, description="这一幕的预计时长，单位为秒。"
    )


class VideoSpec(BaseModel):
    title: str = Field(min_length=1, max_length=30)
    aspect_ratio: Literal["9:16"] = "9:16"
    fps: Literal[30] = 30
    scenes: list[VideoScene] = Field(min_length=1, max_length=6)

    @model_validator(mode="after")
    def validate_scene_id(self):
        expected_ids = [
            f"scene-{index:02d}" for index in range(1, len(self.scenes) + 1)
        ]

        actual_ids = [scene.scene_id for scene in self.scenes]

        if actual_ids != expected_ids:
            raise ValueError("scene_id 必须从 scene-01 开始编号")
        return self

    @property
    def estimated_duration_seconds(self) -> int:
        return sum(scene.duration_seconds for scene in self.scenes)
