"""Stable REST facade for the InterviewPilot backend vertical slice."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated, Any
import uuid

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream import StreamEventType
from deeptutor.interview.agents import InterviewDecisionAgent, LLMSchemaExtractor
from deeptutor.interview.ingestion import (
    JobDescriptionIngestionService,
    JobMatchService,
    ResumeIngestionService,
)
from deeptutor.interview.models import (
    CandidateProfile,
    InterviewStage,
    JobDescriptionProfile,
    ProjectExperience,
    ResumeProfile,
    utc_now,
)
from deeptutor.interview.store import InterviewStore
from deeptutor.interview.workflow import InterviewWorkflow
from deeptutor.runtime.orchestrator import ChatOrchestrator
from deeptutor.utils.document_extractor import DocumentExtractionError, extract_text_from_bytes

router = APIRouter()
MAX_RESUME_BYTES = 8 * 1024 * 1024
ALLOWED_RESUME_SUFFIXES = {".txt", ".md", ".pdf", ".docx"}


def get_interview_store() -> InterviewStore:
    return InterviewStore()


class CandidateUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_role: str | None = None
    experience_level: str | None = None
    years_of_experience: float | None = Field(default=None, ge=0)
    technology_stack: list[str] | None = None
    target_companies: list[str] | None = None
    target_job_description_ref: str | None = None
    resume_summary: str | None = None
    project_experience: list[dict[str, Any]] | None = None
    interview_goals: list[str] | None = None
    communication_preferences: dict[str, str] | None = None
    long_term_career_goals: list[str] | None = None


class InterviewSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    conversation_session_id: str = ""
    session_type: str = "mock_technical"
    target_role: str = ""
    difficulty: str = "medium"
    topics: list[str] = Field(default_factory=list)
    max_questions: int = Field(default=5, ge=1, le=20)
    max_follow_ups: int = Field(default=2, ge=0, le=10)
    timeout_seconds: int = Field(default=1800, ge=30, le=14400)


class StartInterviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_timeout_seconds: float = Field(default=90.0, ge=1.0, le=300.0)


class SubmitAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    submission_id: str = Field(min_length=1, max_length=160)
    answer: str = Field(min_length=1)
    model_timeout_seconds: float = Field(default=90.0, ge=1.0, le=300.0)


class ResumeUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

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


class JobDescriptionIngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1)
    filename: str = "target-job.txt"


class JobDescriptionUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str = Field(min_length=1)
    company: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    must_have_skills: list[str] = Field(default_factory=list)
    preferred_skills: list[str] = Field(default_factory=list)
    experience_requirements: list[str] = Field(default_factory=list)
    domain_requirements: list[str] = Field(default_factory=list)


@router.get("/candidates/{candidate_id}")
async def read_candidate(candidate_id: str):
    profile = get_interview_store().load_candidate_profile(candidate_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Candidate profile not found")
    return profile.model_dump(mode="json")


@router.put("/candidates/{candidate_id}")
async def update_candidate(candidate_id: str, body: CandidateUpdateRequest):
    store = get_interview_store()
    existing = store.load_candidate_profile(candidate_id)
    updates = body.model_dump(exclude_unset=True)
    if existing is None:
        profile = CandidateProfile(candidate_id=candidate_id, **updates)
    else:
        profile = existing.model_copy(
            update={**updates, "updated_at": utc_now(), "version": existing.version + 1}
        )
        profile = CandidateProfile.model_validate(profile.model_dump())
    store.save_candidate_profile(profile)
    return profile.model_dump(mode="json")


@router.get("/candidates/{candidate_id}/context")
async def read_candidate_context(candidate_id: str):
    store = get_interview_store()
    profile = store.load_candidate_profile(candidate_id)
    resume = store.load_resume(candidate_id)
    job = store.load_job_description(candidate_id)
    match = JobMatchService().match(resume, job) if resume and job else None
    return {
        "profile": profile.model_dump(mode="json") if profile else None,
        "resume": resume.model_dump(mode="json") if resume else None,
        "job_description": job.model_dump(mode="json") if job else None,
        "job_match": match.model_dump(mode="json") if match else None,
    }


@router.post("/candidates/{candidate_id}/resume")
async def ingest_resume(candidate_id: str, file: UploadFile = File(...)):
    filename = file.filename or "resume.txt"
    suffix = Path(filename).suffix.casefold()
    if suffix not in ALLOWED_RESUME_SUFFIXES:
        raise HTTPException(status_code=415, detail="Resume must be TXT, Markdown, PDF, or DOCX")
    try:
        raw = await file.read(MAX_RESUME_BYTES + 1)
        if len(raw) > MAX_RESUME_BYTES:
            raise HTTPException(status_code=413, detail="Resume exceeds the 8 MB upload limit")
        text = extract_text_from_bytes(filename, raw, max_chars=120_000)
        model = await ResumeIngestionService(get_interview_store()).ingest(
            candidate_id,
            filename,
            text,
            LLMSchemaExtractor(InterviewDecisionAgent()),
        )
    except HTTPException:
        raise
    except DocumentExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Resume parsing failed: {exc}") from exc
    _sync_candidate_context(candidate_id, resume=model)
    return model.model_dump(mode="json")


@router.put("/candidates/{candidate_id}/resume")
async def correct_resume(candidate_id: str, body: ResumeUpdateRequest):
    store = get_interview_store()
    existing = store.load_resume(candidate_id)
    source_fields = {
        "source_document_ref": existing.source_document_ref if existing else "",
        "source_hash": existing.source_hash if existing else "",
        "version": (existing.version + 1) if existing else 1,
    }
    model = ResumeProfile(
        candidate_id=candidate_id,
        **body.model_dump(),
        **source_fields,
    )
    store.save_resume(model)
    _sync_candidate_context(candidate_id, resume=model)
    return model.model_dump(mode="json")


@router.post("/candidates/{candidate_id}/job-description")
async def ingest_job_description(candidate_id: str, body: JobDescriptionIngestRequest):
    try:
        model = await JobDescriptionIngestionService(get_interview_store()).ingest(
            candidate_id,
            body.filename,
            body.text,
            LLMSchemaExtractor(InterviewDecisionAgent()),
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Job description parsing failed: {exc}") from exc
    _sync_candidate_context(candidate_id, job=model)
    return model.model_dump(mode="json")


@router.put("/candidates/{candidate_id}/job-description")
async def correct_job_description(candidate_id: str, body: JobDescriptionUpdateRequest):
    store = get_interview_store()
    existing = store.load_job_description(candidate_id)
    source_fields = {
        "source_document_ref": existing.source_document_ref if existing else "",
        "source_hash": existing.source_hash if existing else "",
        "version": (existing.version + 1) if existing else 1,
    }
    model = JobDescriptionProfile(
        candidate_id=candidate_id,
        **body.model_dump(),
        **source_fields,
    )
    store.save_job_description(model)
    _sync_candidate_context(candidate_id, job=model)
    return model.model_dump(mode="json")


@router.post("/sessions", status_code=201)
async def create_interview_session(body: InterviewSessionCreateRequest):
    store = get_interview_store()
    profile = store.load_candidate_profile(body.candidate_id)
    session_id = uuid.uuid4().hex
    workflow = InterviewWorkflow(store)
    session = workflow.create(
        session_id=session_id,
        candidate_id=body.candidate_id,
        conversation_session_id=body.conversation_session_id or f"interview-{session_id}",
        session_type=body.session_type,
        target_role=body.target_role or (profile.target_role if profile else ""),
        difficulty=body.difficulty,
        topics=body.topics,
        max_questions=body.max_questions,
        max_follow_ups=body.max_follow_ups,
        timeout_seconds=body.timeout_seconds,
    )
    return session.model_dump(mode="json")


@router.get("/sessions")
async def list_interview_sessions(
    candidate_id: str | None = None,
    status: Annotated[list[InterviewStage] | None, Query()] = None,
    session_type: str | None = None,
    target_role: str | None = None,
    topic: str | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
):
    sessions = get_interview_store().list_sessions(candidate_id)
    if status:
        allowed = set(status)
        sessions = [session for session in sessions if session.stage in allowed]
    if session_type:
        sessions = [session for session in sessions if session.session_type == session_type]
    if target_role:
        needle = target_role.casefold()
        sessions = [session for session in sessions if needle in session.target_role.casefold()]
    if topic:
        needle = topic.casefold()
        sessions = [
            session
            for session in sessions
            if any(needle in item.casefold() for item in session.topics)
        ]
    if date_from:
        sessions = [session for session in sessions if session.updated_at >= date_from]
    if date_to:
        sessions = [session for session in sessions if session.updated_at <= date_to]
    return {"sessions": [session.model_dump(mode="json") for session in sessions]}


@router.post("/sessions/{session_id}/start")
async def start_interview(session_id: str, body: StartInterviewRequest):
    session = _require_session(session_id)
    if session.stage not in {InterviewStage.CREATED, InterviewStage.COMPLETED}:
        raise HTTPException(status_code=409, detail=f"Cannot start from {session.stage.value}")
    return await _run_interview_turn(
        session,
        user_message="Start the interview.",
        config={
            "interview_session_id": session.id,
            "model_timeout_seconds": body.model_timeout_seconds,
        },
    )


@router.post("/sessions/{session_id}/answers")
async def submit_answer(session_id: str, body: SubmitAnswerRequest):
    session = _require_session(session_id)
    return await _run_interview_turn(
        session,
        user_message=body.answer,
        config={
            "interview_session_id": session.id,
            "answer_submission_id": body.submission_id,
            "model_timeout_seconds": body.model_timeout_seconds,
        },
    )


@router.get("/sessions/{session_id}")
async def get_interview_state(session_id: str):
    return _require_session(session_id).model_dump(mode="json")


@router.get("/sessions/{session_id}/history")
async def get_interview_history(session_id: str):
    session = _require_session(session_id)
    return get_interview_store().session_history(session)


@router.get("/sessions/{session_id}/result")
async def get_completed_interview(session_id: str):
    session = _require_session(session_id)
    if session.stage is not InterviewStage.COMPLETED:
        raise HTTPException(status_code=409, detail=f"Session is {session.stage.value}")
    return get_interview_store().session_history(session)


@router.get("/candidates/{candidate_id}/competencies")
async def list_competencies(candidate_id: str):
    states = get_interview_store().list_competencies(candidate_id)
    return {"competencies": [state.model_dump(mode="json") for state in states]}


@router.get("/candidates/{candidate_id}/dashboard")
async def get_candidate_dashboard(candidate_id: str):
    """Aggregate persisted InterviewPilot records without synthesizing a score."""
    store = get_interview_store()
    profile = store.load_candidate_profile(candidate_id)
    resume = store.load_resume(candidate_id)
    job = store.load_job_description(candidate_id)
    sessions = store.list_sessions(candidate_id)
    competencies = store.list_competencies(candidate_id)
    completed = [item for item in sessions if item.stage is InterviewStage.COMPLETED]
    reliable = [item for item in competencies if item.evidence_count > 0]
    strengths = sorted(reliable, key=lambda item: (-item.mastery_score, -item.evidence_count))[:3]
    weaknesses = sorted(reliable, key=lambda item: (item.mastery_score, -item.evidence_count))[:3]
    match = JobMatchService().match(resume, job) if resume and job else None
    weak_topics = [item.topic for item in weaknesses if item.mastery_score < 0.7]
    priority_topics = match.priority_topics if match else []
    focus_topics = list(dict.fromkeys([*weak_topics, *priority_topics]))[:5]
    actions = [_recommended_action(item) for item in weaknesses if item.mastery_score < 0.7]
    if not actions and priority_topics:
        actions = [
            {
                "title": f"Practice {priority_topics[0]}",
                "reason": "The saved target job requires this topic and the interview history has no strong evidence yet.",
                "topic": priority_topics[0],
                "source": "job_match",
            }
        ]
    if not actions:
        actions = [
            {
                "title": "Start a focused mock interview",
                "reason": "There is not enough evaluated interview evidence to identify a durable weak topic.",
                "topic": "",
                "source": "insufficient_evidence",
            }
        ]
    return {
        "candidate_goal": {
            "target_role": (profile.target_role if profile else "") or (job.role if job else ""),
            "target_company": (
                profile.target_companies[0]
                if profile and profile.target_companies
                else (job.company if job else "")
            ),
            "experience_level": (profile.experience_level if profile else "")
            or (resume.experience_level if resume else ""),
        },
        "current_focus": {
            "weak_topics": focus_topics,
            "recommended_actions": actions[:3],
        },
        "interview_activity": {
            "recent_sessions": [item.model_dump(mode="json") for item in sessions[:5]],
            "completed_interviews": len(completed),
        },
        "competency_overview": {
            "top_strengths": [item.model_dump(mode="json") for item in strengths],
            "main_weaknesses": [item.model_dump(mode="json") for item in weaknesses],
        },
        "next_action": actions[0],
    }


@router.get("/candidates/{candidate_id}/competencies/{category}/{topic}")
async def get_competency(candidate_id: str, category: str, topic: str):
    state = get_interview_store().load_competency(candidate_id, topic, category)
    if state is None:
        raise HTTPException(status_code=404, detail="Competency state not found")
    return state.model_dump(mode="json")


def _require_session(session_id: str):
    try:
        session = get_interview_store().load_session(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if session is None:
        raise HTTPException(status_code=404, detail="Interview session not found")
    return session


def _recommended_action(state):
    error = state.error_patterns[-1] if state.error_patterns else "insufficient depth"
    weakness = state.weaknesses[-1] if state.weaknesses else error.replace("_", " ")
    verb = "Re-practice" if "communication" in error else "Review"
    return {
        "title": f"{verb} {state.topic}",
        "reason": (
            f"Mastery is {state.mastery_score:.0%} from {state.evidence_count} evaluated "
            f"answer(s); latest evidence: {weakness}"
        ),
        "topic": state.topic,
        "source": "competency_state",
    }


def _sync_candidate_context(
    candidate_id: str,
    *,
    resume: ResumeProfile | None = None,
    job: JobDescriptionProfile | None = None,
) -> None:
    """Keep the workflow-facing CandidateProfile aligned with corrected material."""
    store = get_interview_store()
    current = store.load_candidate_profile(candidate_id)
    if current is None:
        current = CandidateProfile(candidate_id=candidate_id)
    updates: dict[str, Any] = {"updated_at": utc_now(), "version": current.version + 1}
    if resume is not None:
        updates.update(
            resume_summary=resume.summary,
            technology_stack=resume.technology_stack,
            experience_level=resume.experience_level,
            years_of_experience=resume.years_of_experience,
            project_experience=resume.projects,
        )
    if job is not None:
        updates.update(
            target_role=job.role,
            target_job_description_ref=job.source_document_ref,
        )
    profile = CandidateProfile.model_validate(current.model_copy(update=updates).model_dump())
    store.save_candidate_profile(profile)


async def _run_interview_turn(
    session,
    *,
    user_message: str,
    config: dict[str, Any],
) -> dict[str, Any]:
    context = UnifiedContext(
        session_id=session.conversation_session_id,
        user_message=user_message,
        active_capability="mock_interview",
        config_overrides=config,
        metadata={"interview_session_id": session.id},
    )
    events: list[dict[str, Any]] = []
    result: dict[str, Any] = {}
    async for event in ChatOrchestrator().handle(context):
        events.append(event.to_dict())
        if event.type is StreamEventType.RESULT:
            result = dict(event.metadata)
        elif event.type is StreamEventType.ERROR:
            raise HTTPException(status_code=502, detail=event.content)
    return {"result": result, "events": events}


__all__ = ["router"]
