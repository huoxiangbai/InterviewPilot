from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream_bus import StreamBus
from deeptutor.interview.agents import (
    InterviewDecisionAgent,
    ModelDecisionTimeout,
    StructuredOutputError,
)
from deeptutor.interview.capability import MockInterviewCapability
from deeptutor.interview.memory import InterviewMemoryService
from deeptutor.interview.models import (
    AnswerEvaluation,
    CandidateProfile,
    EvaluationDimension,
    ExtractedMemory,
    FollowUpAction,
    FollowUpDecision,
    InterviewSession,
    InterviewStage,
    MemoryExtraction,
    MemoryKind,
    QuestionDecision,
    SessionSummary,
)
from deeptutor.interview.store import InterviewStore
from deeptutor.interview.workflow import InterviewWorkflow, WorkflowStateError
from deeptutor.services.memory import paths
from deeptutor.services.memory.store import MemoryStore


class DeterministicInterviewAgent:
    def __init__(self, *, follow_up_once: bool = True) -> None:
        self.follow_up_once = follow_up_once
        self.follow_up_decisions = 0
        self.received_profile: CandidateProfile | None = None

    async def generate_question(
        self,
        session,
        *,
        instruction="",
        candidate_profile=None,
        competency_states=None,
    ):
        self.received_profile = candidate_profile
        return QuestionDecision(topic="JVM GC", question="Explain Minor GC and Full GC.")

    async def evaluate_answer(self, session, question, answer):
        dimension = EvaluationDimension(
            score=0.55,
            evidence=[answer.content],
            explanation="The answer is relevant but incomplete.",
        )
        return AnswerEvaluation(
            candidate_id=session.candidate_id,
            interview_session_id=session.id,
            question_id=question.id,
            answer_id=answer.id,
            topic=question.topic,
            correctness=dimension,
            depth=dimension,
            clarity=dimension,
            practical_experience=dimension,
            completeness=dimension,
            strengths=["Identified generational collection"],
            weaknesses=["Did not explain triggers"],
            missing_points=["Full GC triggers"],
            evidence=[answer.content],
            follow_up_topics=["GC triggers"],
        )

    async def decide_follow_up(self, session, evaluation):
        self.follow_up_decisions += 1
        if self.follow_up_once and self.follow_up_decisions == 1:
            return FollowUpDecision(
                action=FollowUpAction.FOLLOW_UP,
                reason="Clarify a concrete missing point.",
                follow_up_question="What can trigger a Full GC?",
            )
        return FollowUpDecision(action=FollowUpAction.FINISH, reason="Depth is sufficient.")

    async def summarize(self, session):
        return SessionSummary(
            summary="Candidate understands GC basics but should review Full GC triggers.",
            strengths=["GC basics"],
            priority_topics=["Full GC triggers"],
            next_steps=["Review collector logs"],
        )

    async def extract_memories(self, session, summary, competency_states):
        return MemoryExtraction(
            candidates=[
                ExtractedMemory(
                    kind=MemoryKind.CANDIDATE_FACT,
                    logical_key="target_role",
                    value="Java Backend Engineer",
                    importance=0.9,
                    confidence=0.95,
                    long_term_value=0.9,
                ),
                ExtractedMemory(
                    kind=MemoryKind.LEARNING_MEMORY,
                    logical_key="jvm_gc_gap",
                    value="Needs review of Full GC triggers",
                    importance=0.8,
                    confidence=0.9,
                    long_term_value=0.85,
                ),
            ]
        )


async def _run(capability, context):
    stream = StreamBus()
    await capability.run(context, stream)
    return list(stream._history)


def _context(session_id: str, *, answer: str = "", submission_id: str = ""):
    return UnifiedContext(
        session_id="conversation-1",
        user_message=answer,
        active_capability="mock_interview",
        config_overrides={
            "candidate_id": "candidate-1",
            "interview_session_id": session_id,
            "answer_submission_id": submission_id,
            "target_role": "Java Backend Engineer",
            "topics": ["JVM GC"],
            "max_questions": 1,
            "max_follow_ups": 1,
        },
    )


@pytest.mark.asyncio
async def test_complete_vertical_slice_persists_and_uses_real_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    memory_root = tmp_path / "memory"
    monkeypatch.setattr(paths, "memory_root", lambda: memory_root)
    paths.ensure_dirs()
    store = InterviewStore(tmp_path / "interview")
    store.save_candidate_profile(
        CandidateProfile(candidate_id="candidate-1", target_role="Java Backend Engineer")
    )
    agent = DeterministicInterviewAgent()
    capability = MockInterviewCapability(
        store=store,
        agent=agent,
        memory_service=InterviewMemoryService(MemoryStore()),
    )

    await _run(capability, _context("session-1"))
    first = store.load_session("session-1")
    assert first is not None and first.stage is InterviewStage.WAITING_ANSWER
    assert agent.received_profile is not None

    await _run(
        capability,
        _context("session-1", answer="Minor GC collects the young generation.", submission_id="a1"),
    )
    after_follow_up = store.load_session("session-1")
    assert after_follow_up is not None
    assert after_follow_up.stage is InterviewStage.WAITING_ANSWER
    assert after_follow_up.follow_up_count == 1

    # Network retry with the same idempotency key must not evaluate the next question.
    evaluation_count = len(after_follow_up.evaluation_ids)
    await _run(
        capability,
        _context("session-1", answer="Minor GC collects the young generation.", submission_id="a1"),
    )
    replayed = store.load_session("session-1")
    assert replayed is not None and len(replayed.evaluation_ids) == evaluation_count

    await _run(
        capability,
        _context(
            "session-1", answer="Allocation failure can trigger collection.", submission_id="a2"
        ),
    )
    completed = InterviewStore(tmp_path / "interview").load_session("session-1")
    assert completed is not None and completed.stage is InterviewStage.COMPLETED
    assert completed.memory_write_completed is True
    assert len(completed.answers) == 2
    assert len(completed.evaluation_ids) == 2
    assert len(completed.learning_event_ids) == 2
    assert len(completed.competency_change_ids) == 2
    assert store.load_competency("candidate-1", "JVM GC") is not None
    history = store.session_history(completed)
    assert len(history["competency_changes"]) == 2
    assert history["competency_changes"][0]["evidence_count_after"] == 1

    l2 = MemoryStore().read_doc("L2", "interview")
    l3 = MemoryStore().read_doc("L3", "profile")
    sections = {entry.section for entry in l2.all_entries()}
    assert {"Interview Episodes", "Learning Memory"} <= sections
    assert any(entry.section == "Candidate Facts" for entry in l3.all_entries())

    # Completed replay is read-only: no duplicate memories or learning events.
    l2_count = len(l2.all_entries())
    await _run(capability, _context("session-1", submission_id="unused"))
    assert len(MemoryStore().read_doc("L2", "interview").all_entries()) == l2_count


def test_invalid_transition_is_rejected_and_session_reloads(tmp_path: Path) -> None:
    store = InterviewStore(tmp_path)
    workflow = InterviewWorkflow(store)
    session = workflow.create(
        session_id="s",
        candidate_id="c",
        conversation_session_id="chat",
        session_type="mock",
        target_role="Backend",
        difficulty="medium",
        topics=[],
        max_questions=1,
        max_follow_ups=0,
        timeout_seconds=60,
    )
    with pytest.raises(WorkflowStateError):
        workflow.record_answer(session, "answer", submission_id="submission-1")
    assert InterviewStore(tmp_path).load_session("s").stage is InterviewStage.CREATED


class FailingAgent(DeterministicInterviewAgent):
    def __init__(self, error: Exception) -> None:
        super().__init__(follow_up_once=False)
        self.error = error

    async def evaluate_answer(self, session, question, answer):
        raise self.error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "code"),
    [
        (StructuredOutputError("answer_evaluation", "missing fields"), "STRUCTURED_OUTPUT_INVALID"),
        (ModelDecisionTimeout("answer_evaluation", 1), "MODEL_TIMEOUT"),
        (RuntimeError("provider unavailable"), "CAPABILITY_FAILURE"),
    ],
)
async def test_capability_failure_is_persisted(tmp_path: Path, error: Exception, code: str) -> None:
    store = InterviewStore(tmp_path)
    capability = MockInterviewCapability(store=store, agent=FailingAgent(error))
    await _run(capability, _context("failed-session"))
    with pytest.raises(type(error)):
        await _run(
            capability,
            _context("failed-session", answer="answer", submission_id="submission-1"),
        )
    failed = InterviewStore(tmp_path).load_session("failed-session")
    assert failed is not None
    assert failed.stage is InterviewStage.FAILED
    assert failed.failure_code == code
    assert failed.failure_stage == InterviewStage.EVALUATING.value


class FailingMemoryService:
    async def consider(self, *args, **kwargs):
        raise RuntimeError("memory backend unavailable")


@pytest.mark.asyncio
async def test_memory_failure_prevents_completion(tmp_path: Path) -> None:
    store = InterviewStore(tmp_path)
    capability = MockInterviewCapability(
        store=store,
        agent=DeterministicInterviewAgent(follow_up_once=False),
        memory_service=FailingMemoryService(),
    )
    await _run(capability, _context("memory-failure"))
    with pytest.raises(RuntimeError, match="memory backend unavailable"):
        await _run(
            capability,
            _context("memory-failure", answer="answer", submission_id="submission-1"),
        )
    failed = store.load_session("memory-failure")
    assert failed is not None and failed.stage is InterviewStage.FAILED
    assert failed.failure_stage == InterviewStage.SUMMARY.value
    assert failed.memory_write_completed is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        json.dumps({"candidate_id": "c"}),
        json.dumps({"topic": 123, "question": ["wrong type"]}),
    ],
)
async def test_structured_output_rejects_malformed_partial_and_wrong_types(raw: str) -> None:
    agent = object.__new__(InterviewDecisionAgent)
    agent.decision_timeout_seconds = 1

    async def response(**kwargs):
        return raw

    agent.call_llm = response
    with pytest.raises(StructuredOutputError):
        await agent._structured("prompt", QuestionDecision, stage="question_generation")


@pytest.mark.asyncio
async def test_structured_output_timeout_is_explicit() -> None:
    agent = object.__new__(InterviewDecisionAgent)
    agent.decision_timeout_seconds = 0.01

    async def slow(**kwargs):
        await asyncio.sleep(1)
        return "{}"

    agent.call_llm = slow
    with pytest.raises(ModelDecisionTimeout):
        await agent._structured("prompt", QuestionDecision, stage="question_generation")
