from __future__ import annotations

import json
from pathlib import Path

import pytest

from deeptutor.interview.ingestion import (
    JobDescriptionIngestionService,
    JobMatchService,
    ResumeIngestionService,
)
from deeptutor.interview.learning import CompetencyStateUpdater, LearningEventFactory
from deeptutor.interview.memory import MemoryWritePolicy
from deeptutor.interview.models import (
    AnswerEvaluation,
    EvaluationDimension,
    FollowUpAction,
    FollowUpDecision,
    MemoryAction,
    MemoryCandidate,
    MemoryKind,
    QuestionDecision,
)
from deeptutor.interview.rag import KnowledgeSource, RAGDecisionPolicy
from deeptutor.interview.store import InterviewStore
from deeptutor.interview.workflow import InterviewWorkflow


class FakeExtractor:
    async def extract(self, text, schema, *, document_type):
        if document_type == "resume":
            return {
                "candidate_id": "overwritten",
                "summary": "Java backend engineer",
                "years_of_experience": 6,
                "technology_stack": ["Java", "Redis"],
                "projects": [
                    {
                        "name": "orders",
                        "role": "backend owner",
                        "technologies": ["Java", "Kafka"],
                    }
                ],
            }
        return {
            "candidate_id": "overwritten",
            "role": "Senior Backend Engineer",
            "must_have_skills": ["Java", "Kafka", "Kubernetes"],
            "preferred_skills": ["Redis Cluster"],
        }


@pytest.mark.asyncio
async def test_schema_ingestion_keeps_source_and_search_context(tmp_path: Path) -> None:
    store = InterviewStore(tmp_path)
    resume = await ResumeIngestionService(store).ingest(
        "candidate-1", "resume.txt", "resume body", FakeExtractor()
    )
    jd = await JobDescriptionIngestionService(store).ingest(
        "candidate-1", "jd.txt", "jd body", FakeExtractor()
    )

    assert resume.candidate_id == jd.candidate_id == "candidate-1"
    assert resume.projects[0].responsibilities == []
    assert (tmp_path / resume.source_document_ref).read_text() == "resume body"
    search = json.loads((tmp_path / "search/candidate-1--resume.json").read_text())
    assert any(chunk["metadata"]["type"] == "resume_project" for chunk in search["chunks"])


def test_job_match_has_evidence_buckets_and_no_fake_score(tmp_path: Path) -> None:
    # Build through the ingestion schema models, then verify the public result contract.
    from deeptutor.interview.models import JobDescriptionProfile, ResumeProfile

    resume = ResumeProfile(candidate_id="c", technology_stack=["Java", "Redis"])
    jd = JobDescriptionProfile(
        candidate_id="c",
        role="Backend",
        must_have_skills=["Java", "Kubernetes"],
        preferred_skills=["Redis Cluster"],
    )
    result = JobMatchService().match(resume, jd)
    assert [item.requirement for item in result.strong_matches] == ["Java"]
    assert [item.requirement for item in result.partial_matches] == ["Redis Cluster"]
    assert [item.requirement for item in result.missing_skills] == ["Kubernetes"]
    assert "score" not in result.model_dump()


def test_memory_policy_updates_only_materially_stronger_conflict() -> None:
    policy = MemoryWritePolicy()
    base = dict(
        kind=MemoryKind.CANDIDATE_FACT,
        logical_key="years_of_experience",
        value="6",
        evidence_ref="interview:test",
        importance=0.9,
        novelty=0.8,
        repetition=1,
        contradiction=0.9,
        long_term_value=0.9,
        existing_confidence=0.7,
    )
    uncertain = MemoryCandidate(confidence=0.75, **base)
    stronger = MemoryCandidate(confidence=0.85, **base)
    target = "m_01HZK4ABCDEFGHJKMNPQRSTVWX"
    assert policy.decide(uncertain, target_entry_id=target).action is MemoryAction.IGNORE
    assert policy.decide(stronger, target_entry_id=target).action is MemoryAction.UPDATE


def test_learning_state_is_capped_with_one_evidence() -> None:
    dimension = EvaluationDimension(score=0.9, evidence=["correct detail"], explanation="good")
    evaluation = AnswerEvaluation(
        candidate_id="c",
        interview_session_id="s",
        question_id="q",
        answer_id="a",
        topic="JVM GC",
        correctness=dimension,
        depth=dimension,
        clarity=dimension,
        practical_experience=dimension,
        completeness=dimension,
    )
    event = LearningEventFactory().from_evaluation(evaluation)
    state = CompetencyStateUpdater().update(None, [event])
    assert state.mastery_score == 0.5
    assert state.evidence_count == 1
    assert state.next_review_at is not None


def test_workflow_enforces_question_and_follow_up_limits(tmp_path: Path) -> None:
    store = InterviewStore(tmp_path)
    workflow = InterviewWorkflow(store)
    session = workflow.create(
        session_id="session-1",
        candidate_id="candidate-1",
        conversation_session_id="chat-1",
        session_type="mock_technical",
        target_role="Backend",
        difficulty="medium",
        topics=["JVM"],
        max_questions=1,
        max_follow_ups=0,
        timeout_seconds=60,
    )
    session = workflow.introduce(session)
    session, question = workflow.ask_main(
        session, QuestionDecision(topic="JVM", question="Explain GC")
    )
    session, answer = workflow.record_answer(
        session,
        "It reclaims unreachable objects.",
        submission_id="submission-1",
    )
    dimension = EvaluationDimension(score=0.6, evidence=[answer.content], explanation="partial")
    evaluation = AnswerEvaluation(
        candidate_id="candidate-1",
        interview_session_id=session.id,
        question_id=question.id,
        answer_id=answer.id,
        topic="JVM",
        correctness=dimension,
        depth=dimension,
        clarity=dimension,
        practical_experience=dimension,
        completeness=dimension,
    )
    session = workflow.record_evaluation(session, evaluation)
    decision = workflow.enforce_decision(
        session,
        FollowUpDecision(
            action=FollowUpAction.FOLLOW_UP,
            reason="probe",
            follow_up_question="What are the collectors?",
        ),
    )
    assert decision.action is FollowUpAction.FINISH
    assert store.load_session(session.id) is not None


def test_rag_policy_retrieves_only_when_task_needs_sources() -> None:
    policy = RAGDecisionPolicy()
    project = policy.decide("project_interview", "根据我的简历问项目")
    assert project.retrieve is True
    assert KnowledgeSource.RESUME in project.sources
    assert policy.decide("follow_up", "继续追问刚才的回答").retrieve is False


def test_minimum_dataset_covers_required_groups() -> None:
    path = Path(__file__).parents[2] / "deeptutor/interview/evaluation/dataset.json"
    dataset = json.loads(path.read_text(encoding="utf-8"))
    groups = {case["group"] for case in dataset}
    assert {"tool_selection", "interview_behavior", "memory", "rag"} <= groups
    assert len(dataset) >= 15
