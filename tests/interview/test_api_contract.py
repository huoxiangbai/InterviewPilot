from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.api.routers import interview as api
from deeptutor.interview.models import CompetencyState, InterviewSession, InterviewStage
from deeptutor.interview.store import InterviewStore


def test_interview_router_exposes_frontend_contract() -> None:
    routes = {(method, route.path) for route in api.router.routes for method in route.methods}
    assert ("GET", "/candidates/{candidate_id}") in routes
    assert ("PUT", "/candidates/{candidate_id}") in routes
    assert ("GET", "/candidates/{candidate_id}/context") in routes
    assert ("POST", "/candidates/{candidate_id}/resume") in routes
    assert ("PUT", "/candidates/{candidate_id}/resume") in routes
    assert ("POST", "/candidates/{candidate_id}/job-description") in routes
    assert ("PUT", "/candidates/{candidate_id}/job-description") in routes
    assert ("POST", "/sessions") in routes
    assert ("GET", "/sessions") in routes
    assert ("POST", "/sessions/{session_id}/start") in routes
    assert ("POST", "/sessions/{session_id}/answers") in routes
    assert ("GET", "/sessions/{session_id}") in routes
    assert ("GET", "/sessions/{session_id}/history") in routes
    assert ("GET", "/sessions/{session_id}/result") in routes
    assert ("GET", "/candidates/{candidate_id}/competencies") in routes
    assert ("GET", "/candidates/{candidate_id}/dashboard") in routes


@pytest.mark.asyncio
async def test_candidate_and_created_session_persist_through_api_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = InterviewStore(tmp_path)
    monkeypatch.setattr(api, "get_interview_store", lambda: store)

    profile = await api.update_candidate(
        "candidate-1",
        api.CandidateUpdateRequest(
            target_role="Java Backend Engineer",
            years_of_experience=6,
            technology_stack=["Java", "Kafka"],
        ),
    )
    assert profile["candidate_id"] == "candidate-1"
    assert (await api.read_candidate("candidate-1"))["version"] == 1

    session = await api.create_interview_session(
        api.InterviewSessionCreateRequest(
            candidate_id="candidate-1",
            topics=["JVM GC"],
            max_questions=2,
        )
    )
    assert session["stage"] == "CREATED"
    assert session["target_role"] == "Java Backend Engineer"
    reloaded = await api.get_interview_state(session["id"])
    assert reloaded["candidate_id"] == "candidate-1"


@pytest.mark.asyncio
async def test_corrected_materials_form_persisted_candidate_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = InterviewStore(tmp_path)
    monkeypatch.setattr(api, "get_interview_store", lambda: store)

    resume = await api.correct_resume(
        "candidate-1",
        api.ResumeUpdateRequest(
            name="Ada",
            summary="Built production Python services.",
            years_of_experience=5,
            technology_stack=["Python", "FastAPI"],
            education=["BSc Computer Science"],
        ),
    )
    job = await api.correct_job_description(
        "candidate-1",
        api.JobDescriptionUpdateRequest(
            role="Staff Backend Engineer",
            responsibilities=["Lead service architecture"],
            must_have_skills=["Python"],
            preferred_skills=["Kubernetes"],
            experience_requirements=["5+ years"],
        ),
    )
    context = await api.read_candidate_context("candidate-1")

    assert resume["education"] == ["BSc Computer Science"]
    assert job["role"] == "Staff Backend Engineer"
    assert context["profile"]["target_role"] == "Staff Backend Engineer"
    assert context["profile"]["technology_stack"] == ["Python", "FastAPI"]
    assert context["job_match"]["strong_matches"][0]["requirement"] == "Python"


@pytest.mark.asyncio
async def test_dashboard_aggregates_only_persisted_goal_activity_and_competency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = InterviewStore(tmp_path)
    monkeypatch.setattr(api, "get_interview_store", lambda: store)
    await api.update_candidate(
        "candidate-1",
        api.CandidateUpdateRequest(
            target_role="Java Backend Engineer",
            target_companies=["Example Corp"],
            experience_level="senior",
        ),
    )
    store.save_session(
        InterviewSession(
            id="session-1",
            candidate_id="candidate-1",
            conversation_session_id="chat-1",
            stage=InterviewStage.COMPLETED,
            target_role="Java Backend Engineer",
            topics=["Redis persistence"],
            summary="Completed from real evaluation records.",
        )
    )
    store.save_competency(
        CompetencyState(
            candidate_id="candidate-1",
            topic="Redis persistence",
            mastery_score=0.42,
            confidence=0.72,
            evidence_count=3,
            weaknesses=["Did not distinguish AOF fsync policies"],
            error_patterns=["incomplete_answer"],
            last_update_reason="latest=partial, evidence_count=3",
        )
    )

    dashboard = await api.get_candidate_dashboard("candidate-1")
    completed = await api.list_interview_sessions(
        candidate_id="candidate-1", status=[InterviewStage.COMPLETED]
    )

    assert dashboard["candidate_goal"] == {
        "target_role": "Java Backend Engineer",
        "target_company": "Example Corp",
        "experience_level": "senior",
    }
    assert dashboard["interview_activity"]["completed_interviews"] == 1
    assert [item["id"] for item in completed["sessions"]] == ["session-1"]
    assert dashboard["next_action"]["source"] == "competency_state"
    assert "3 evaluated answer" in dashboard["next_action"]["reason"]
    assert "readiness_score" not in dashboard
