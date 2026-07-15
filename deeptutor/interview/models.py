"""Typed InterviewPilot domain models.

The models are deliberately separate from chat history, agent runtime state,
and DeepTutor's long-term-memory documents.  References connect those stores;
none of these models embeds an entire conversation or memory workbench.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator


def utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectExperience(StrictModel):
    name: str
    role: str = ""
    summary: str = ""
    technologies: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    challenges: list[str] = Field(default_factory=list)
    outcomes: list[str] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)


class CandidateProfile(StrictModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    candidate_id: str
    target_role: str = ""
    experience_level: str = ""
    years_of_experience: float = Field(default=0.0, ge=0)
    technology_stack: list[str] = Field(default_factory=list)
    target_companies: list[str] = Field(default_factory=list)
    target_job_description_ref: str = ""
    resume_summary: str = ""
    project_experience: list[ProjectExperience] = Field(default_factory=list)
    interview_goals: list[str] = Field(default_factory=list)
    communication_preferences: dict[str, str] = Field(default_factory=dict)
    long_term_career_goals: list[str] = Field(default_factory=list)
    version: int = 1
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class ResumeProfile(StrictModel):
    """Schema-validated extraction; source text is stored separately."""

    candidate_id: str
    name: str = ""
    headline: str = ""
    summary: str = ""
    years_of_experience: float = Field(default=0.0, ge=0)
    experience_level: str = ""
    technology_stack: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    companies: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    projects: list[ProjectExperience] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)
    source_document_ref: str = ""
    source_hash: str = ""
    version: int = 1


class JobDescriptionProfile(StrictModel):
    candidate_id: str
    role: str
    company: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    must_have_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    experience_requirements: list[str] = Field(default_factory=list)
    domain_requirements: list[str] = Field(default_factory=list)
    source_document_ref: str = ""
    source_hash: str = ""
    version: int = 1


class MatchFinding(StrictModel):
    requirement: str
    evidence: list[str] = Field(default_factory=list)
    explanation: str


class JobMatchResult(StrictModel):
    strong_matches: list[MatchFinding] = Field(default_factory=list)
    partial_matches: list[MatchFinding] = Field(default_factory=list)
    missing_skills: list[MatchFinding] = Field(default_factory=list)
    interview_risks: list[str] = Field(default_factory=list)
    priority_topics: list[str] = Field(default_factory=list)
    # No percentage/score: the first version has no calibrated denominator.


class EvaluationDimension(StrictModel):
    score: float = Field(ge=0.0, le=1.0)
    evidence: list[str] = Field(default_factory=list)
    explanation: str


class AnswerEvaluation(StrictModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    candidate_id: str
    interview_session_id: str
    question_id: str
    answer_id: str
    topic: str
    correctness: EvaluationDimension
    depth: EvaluationDimension
    clarity: EvaluationDimension
    practical_experience: EvaluationDimension
    completeness: EvaluationDimension
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    missing_points: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    follow_up_topics: list[str] = Field(default_factory=list)
    follow_up_questions: list[str] = Field(default_factory=list)
    improved_answer_structure: list[str] = Field(default_factory=list)
    rubric_version: str = "v1"
    evaluated_at: datetime = Field(default_factory=utc_now)

    def dimension_scores(self) -> dict[str, float]:
        return {
            "correctness": self.correctness.score,
            "depth": self.depth.score,
            "clarity": self.clarity.score,
            "practical_experience": self.practical_experience.score,
            "completeness": self.completeness.score,
        }


class LearningEventResult(str, Enum):
    CORRECT = "correct"
    PARTIAL = "partial"
    INCORRECT = "incorrect"


class LearningEvent(StrictModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    candidate_id: str
    interview_session_id: str
    evaluation_id: str
    topic: str
    category: str = "technical"
    result: LearningEventResult
    error_type: str = ""
    confidence: float = Field(ge=0.0, le=1.0)
    evidence: str
    created_at: datetime = Field(default_factory=utc_now)


class CompetencyState(StrictModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    candidate_id: str
    topic: str
    category: str = "technical"
    mastery_score: float = Field(default=0.0, ge=0.0, le=1.0)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_count: int = Field(default=0, ge=0)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    error_patterns: list[str] = Field(default_factory=list)
    event_ids: list[str] = Field(default_factory=list)
    last_practiced_at: datetime | None = None
    next_review_at: datetime | None = None
    last_update_reason: str = ""
    version: int = 1


class CompetencyChange(StrictModel):
    """Immutable explanation of one interview's effect on a competency."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    candidate_id: str
    interview_session_id: str
    learning_event_id: str
    topic: str
    category: str = "technical"
    mastery_before: float = Field(ge=0.0, le=1.0)
    mastery_after: float = Field(ge=0.0, le=1.0)
    confidence_before: float = Field(ge=0.0, le=1.0)
    confidence_after: float = Field(ge=0.0, le=1.0)
    evidence_count_before: int = Field(ge=0)
    evidence_count_after: int = Field(ge=0)
    reason: str
    changed_at: datetime = Field(default_factory=utc_now)


class InterviewStage(str, Enum):
    CREATED = "CREATED"
    INTRODUCTION = "INTRODUCTION"
    ASKING = "ASKING"
    WAITING_ANSWER = "WAITING_ANSWER"
    EVALUATING = "EVALUATING"
    FOLLOW_UP_DECISION = "FOLLOW_UP_DECISION"
    SUMMARY = "SUMMARY"
    UPDATE_COMPETENCY = "UPDATE_COMPETENCY"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class FollowUpAction(str, Enum):
    FOLLOW_UP = "FOLLOW_UP"
    NEXT_TOPIC = "NEXT_TOPIC"
    FINISH = "FINISH"


class InterviewQuestion(StrictModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    topic: str
    prompt: str
    parent_question_id: str | None = None
    sequence: int = Field(ge=1)
    asked_at: datetime = Field(default_factory=utc_now)


class InterviewAnswer(StrictModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    question_id: str
    submission_id: str
    content: str
    answered_at: datetime = Field(default_factory=utc_now)


class InterviewSession(StrictModel):
    id: str
    candidate_id: str
    conversation_session_id: str
    session_type: str = "mock_technical"
    target_role: str = ""
    difficulty: str = "medium"
    topics: list[str] = Field(default_factory=list)
    stage: InterviewStage = InterviewStage.CREATED
    questions: list[InterviewQuestion] = Field(default_factory=list)
    answers: list[InterviewAnswer] = Field(default_factory=list)
    evaluation_ids: list[str] = Field(default_factory=list)
    learning_event_ids: list[str] = Field(default_factory=list)
    competency_change_ids: list[str] = Field(default_factory=list)
    memory_entry_ids: list[str] = Field(default_factory=list)
    memory_write_completed: bool = False
    summary: str = ""
    question_count: int = Field(default=0, ge=0)
    follow_up_count: int = Field(default=0, ge=0)
    max_questions: int = Field(default=5, ge=1, le=20)
    max_follow_ups: int = Field(default=2, ge=0, le=10)
    timeout_seconds: int = Field(default=1800, ge=30, le=14400)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    failed_at: datetime | None = None
    failure_code: str = ""
    failure_message: str = ""
    failure_stage: str = ""
    updated_at: datetime = Field(default_factory=utc_now)
    version: int = 1

    @model_validator(mode="after")
    def counters_match_collections(self) -> "InterviewSession":
        if self.question_count < len([q for q in self.questions if q.parent_question_id is None]):
            raise ValueError("question_count cannot be lower than main question count")
        return self


class QuestionDecision(StrictModel):
    topic: str
    question: str
    rationale: str = ""


class FollowUpDecision(StrictModel):
    action: FollowUpAction
    reason: str
    follow_up_question: str = ""

    @model_validator(mode="after")
    def follow_up_requires_question(self) -> "FollowUpDecision":
        if self.action is FollowUpAction.FOLLOW_UP and not self.follow_up_question.strip():
            raise ValueError("FOLLOW_UP requires follow_up_question")
        return self


class SessionSummary(StrictModel):
    summary: str
    strengths: list[str] = Field(default_factory=list)
    priority_topics: list[str] = Field(default_factory=list)
    next_steps: list[str] = Field(default_factory=list)


class MemoryKind(str, Enum):
    CANDIDATE_FACT = "candidate_fact"
    INTERVIEW_EPISODE = "interview_episode"
    LEARNING_MEMORY = "learning_memory"


class MemoryAction(str, Enum):
    SAVE = "SAVE"
    MERGE = "MERGE"
    UPDATE = "UPDATE"
    IGNORE = "IGNORE"


class ExtractedMemory(StrictModel):
    kind: MemoryKind
    logical_key: str
    value: str
    importance: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    long_term_value: float = Field(ge=0.0, le=1.0)


class MemoryExtraction(StrictModel):
    candidates: list[ExtractedMemory] = Field(default_factory=list)


class MemoryCandidate(StrictModel):
    kind: MemoryKind
    logical_key: str
    value: str
    evidence_ref: str
    importance: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    novelty: float = Field(ge=0.0, le=1.0)
    repetition: int = Field(default=1, ge=1)
    contradiction: float = Field(default=0.0, ge=0.0, le=1.0)
    long_term_value: float = Field(ge=0.0, le=1.0)
    existing_confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class MemoryDecision(StrictModel):
    action: MemoryAction
    reason: str
    target_entry_id: str | None = None


class RAGEvidence(StrictModel):
    content: str
    source: str
    relevance: float = Field(ge=0.0, le=1.0)
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


InterviewResult = Literal["correct", "partial", "incorrect"]


__all__ = [
    "AnswerEvaluation",
    "CandidateProfile",
    "CompetencyChange",
    "CompetencyState",
    "EvaluationDimension",
    "ExtractedMemory",
    "FollowUpAction",
    "FollowUpDecision",
    "InterviewAnswer",
    "InterviewQuestion",
    "InterviewSession",
    "InterviewStage",
    "JobDescriptionProfile",
    "JobMatchResult",
    "LearningEvent",
    "LearningEventResult",
    "MatchFinding",
    "MemoryAction",
    "MemoryCandidate",
    "MemoryDecision",
    "MemoryKind",
    "MemoryExtraction",
    "ProjectExperience",
    "QuestionDecision",
    "RAGEvidence",
    "ResumeProfile",
    "SessionSummary",
    "utc_now",
]
