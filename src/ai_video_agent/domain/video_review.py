from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ReviewDecision = Literal["approve", "request_revision"]
MAX_REVISIONS = 1


class ReviewDecisionOption(BaseModel):
    value: ReviewDecision
    label: str
    description: str


class ReviewDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    feedback: str | None = Field(default=None, max_length=2_000)

    @field_validator("feedback")
    @classmethod
    def normalize_feedback(cls, value: str | None) -> str | None:
        return (value.strip() or None) if value is not None else None

    @model_validator(mode="after")
    def validate_feedback(self):
        if self.decision == "request_revision" and not self.feedback:
            raise ValueError("反馈修改需要填写具体意见")
        if self.decision == "approve" and self.feedback is not None:
            raise ValueError("通过审核只需提交 approve")
        return self


class FinalApprovalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve"]


class ReviewInterruptPayload(BaseModel):
    kind: Literal["video_review"] = "video_review"
    version: Literal[1] = 1
    question: str
    report_path: str
    snapshot_paths: list[str] = Field(min_length=4, max_length=4)
    project_path: str
    review_count: int = Field(ge=0, le=MAX_REVISIONS)
    max_revision_count: Literal[1] = MAX_REVISIONS
    options: list[ReviewDecisionOption] = Field(min_length=1, max_length=2)
    instruction: str
    response_schema: dict[str, object]
