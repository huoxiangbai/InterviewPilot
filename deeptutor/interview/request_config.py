"""Public request contract for the mock interview capability."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class MockInterviewRequestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str = "anonymous"
    interview_session_id: str = ""
    answer_submission_id: str = Field(default="", max_length=160)
    session_type: str = "mock_technical"
    target_role: str = ""
    difficulty: str = "medium"
    topics: list[str] = Field(default_factory=list)
    max_questions: int = Field(default=5, ge=1, le=20)
    max_follow_ups: int = Field(default=2, ge=0, le=10)
    timeout_seconds: int = Field(default=1800, ge=30, le=14400)
    model_timeout_seconds: float = Field(default=90.0, ge=1.0, le=300.0)


__all__ = ["MockInterviewRequestConfig"]
