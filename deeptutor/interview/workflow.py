"""Deterministic mock-interview state machine and limit enforcement."""

from __future__ import annotations

from datetime import timedelta

from .models import (
    AnswerEvaluation,
    FollowUpAction,
    FollowUpDecision,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    InterviewStage,
    QuestionDecision,
    SessionSummary,
    utc_now,
)
from .store import InterviewStore


class WorkflowStateError(ValueError):
    pass


class DuplicateSubmissionError(WorkflowStateError):
    pass


class InterviewWorkflow:
    def __init__(self, store: InterviewStore) -> None:
        self.store = store

    def create(
        self,
        *,
        session_id: str,
        candidate_id: str,
        conversation_session_id: str,
        session_type: str,
        target_role: str,
        difficulty: str,
        topics: list[str],
        max_questions: int,
        max_follow_ups: int,
        timeout_seconds: int,
    ) -> InterviewSession:
        if self.store.load_session(session_id) is not None:
            raise WorkflowStateError(f"interview session already exists: {session_id}")
        session = InterviewSession(
            id=session_id,
            candidate_id=candidate_id,
            conversation_session_id=conversation_session_id,
            session_type=session_type,
            target_role=target_role,
            difficulty=difficulty,
            topics=topics,
            max_questions=max_questions,
            max_follow_ups=max_follow_ups,
            timeout_seconds=timeout_seconds,
        )
        self.store.save_session(session)
        return session

    def introduce(self, session: InterviewSession) -> InterviewSession:
        self._expect(session, InterviewStage.CREATED)
        return self._save(session, stage=InterviewStage.INTRODUCTION, started_at=utc_now())

    def ask_main(
        self, session: InterviewSession, decision: QuestionDecision
    ) -> tuple[InterviewSession, InterviewQuestion]:
        self._expect(session, InterviewStage.INTRODUCTION, InterviewStage.FOLLOW_UP_DECISION)
        if session.question_count >= session.max_questions:
            raise WorkflowStateError("maximum main question count reached")
        session = self._save(session, stage=InterviewStage.ASKING)
        question = InterviewQuestion(
            topic=decision.topic,
            prompt=decision.question,
            sequence=len(session.questions) + 1,
        )
        return (
            self._save(
                session,
                stage=InterviewStage.WAITING_ANSWER,
                questions=[*session.questions, question],
                question_count=session.question_count + 1,
            ),
            question,
        )

    def ask_follow_up(
        self, session: InterviewSession, question_text: str
    ) -> tuple[InterviewSession, InterviewQuestion]:
        self._expect(session, InterviewStage.FOLLOW_UP_DECISION)
        if session.follow_up_count >= session.max_follow_ups:
            raise WorkflowStateError("maximum follow-up count reached")
        session = self._save(session, stage=InterviewStage.ASKING)
        parent = session.questions[-1]
        question = InterviewQuestion(
            topic=parent.topic,
            prompt=question_text,
            parent_question_id=parent.id,
            sequence=len(session.questions) + 1,
        )
        return (
            self._save(
                session,
                stage=InterviewStage.WAITING_ANSWER,
                questions=[*session.questions, question],
                follow_up_count=session.follow_up_count + 1,
            ),
            question,
        )

    def record_answer(
        self, session: InterviewSession, content: str, *, submission_id: str
    ) -> tuple[InterviewSession, InterviewAnswer]:
        self._expect(session, InterviewStage.WAITING_ANSWER)
        self._ensure_not_timed_out(session)
        if any(answer.submission_id == submission_id for answer in session.answers):
            raise DuplicateSubmissionError(f"answer submission already processed: {submission_id}")
        if not content.strip():
            raise WorkflowStateError("answer cannot be empty")
        if not submission_id.strip():
            raise WorkflowStateError("submission_id cannot be empty")
        answer = InterviewAnswer(
            question_id=session.questions[-1].id,
            submission_id=submission_id,
            content=content.strip(),
        )
        return (
            self._save(
                session,
                stage=InterviewStage.EVALUATING,
                answers=[*session.answers, answer],
            ),
            answer,
        )

    def record_evaluation(
        self, session: InterviewSession, evaluation: AnswerEvaluation
    ) -> InterviewSession:
        self._expect(session, InterviewStage.EVALUATING)
        return self._save(
            session,
            stage=InterviewStage.FOLLOW_UP_DECISION,
            evaluation_ids=[*session.evaluation_ids, evaluation.id],
        )

    def attach_learning_event(self, session: InterviewSession, event_id: str) -> InterviewSession:
        self._expect(session, InterviewStage.FOLLOW_UP_DECISION)
        return self._save(
            session,
            learning_event_ids=[*session.learning_event_ids, event_id],
        )

    def attach_competency_change(
        self, session: InterviewSession, change_id: str
    ) -> InterviewSession:
        self._expect(session, InterviewStage.FOLLOW_UP_DECISION)
        if change_id in session.competency_change_ids:
            return session
        return self._save(
            session,
            competency_change_ids=[*session.competency_change_ids, change_id],
        )

    def enforce_decision(
        self, session: InterviewSession, decision: FollowUpDecision
    ) -> FollowUpDecision:
        self._expect(session, InterviewStage.FOLLOW_UP_DECISION)
        if session.question_count >= session.max_questions:
            follow_up_available = session.follow_up_count < session.max_follow_ups
            if decision.action is FollowUpAction.FOLLOW_UP and follow_up_available:
                return decision
            return FollowUpDecision(action=FollowUpAction.FINISH, reason="question limit reached")
        if (
            decision.action is FollowUpAction.FOLLOW_UP
            and session.follow_up_count >= session.max_follow_ups
        ):
            return FollowUpDecision(
                action=FollowUpAction.NEXT_TOPIC, reason="follow-up limit reached"
            )
        return decision

    def begin_summary(self, session: InterviewSession) -> InterviewSession:
        self._expect(session, InterviewStage.FOLLOW_UP_DECISION)
        return self._save(session, stage=InterviewStage.SUMMARY)

    def mark_memory_written(
        self, session: InterviewSession, entry_ids: list[str]
    ) -> InterviewSession:
        self._expect(session, InterviewStage.SUMMARY)
        if session.memory_write_completed:
            return session
        return self._save(
            session,
            memory_write_completed=True,
            memory_entry_ids=list(dict.fromkeys(entry_ids)),
        )

    def finish(self, session: InterviewSession, summary: SessionSummary) -> InterviewSession:
        self._expect(session, InterviewStage.SUMMARY)
        if not session.memory_write_completed:
            raise WorkflowStateError("session cannot complete before memory integration")
        session = self._save(
            session,
            stage=InterviewStage.UPDATE_COMPETENCY,
            summary=summary.summary,
        )
        return self._save(session, stage=InterviewStage.COMPLETED, completed_at=utc_now())

    def mark_failed(
        self,
        session: InterviewSession,
        *,
        code: str,
        message: str,
    ) -> InterviewSession:
        if session.stage is InterviewStage.COMPLETED:
            return session
        if session.stage is InterviewStage.FAILED:
            return session
        return self._save(
            session,
            stage=InterviewStage.FAILED,
            failed_at=utc_now(),
            failure_code=code,
            failure_message=message[:2000],
            failure_stage=session.stage.value,
        )

    def _ensure_not_timed_out(self, session: InterviewSession) -> None:
        if session.started_at and utc_now() > session.started_at + timedelta(
            seconds=session.timeout_seconds
        ):
            raise WorkflowStateError("interview session timed out")

    @staticmethod
    def _expect(session: InterviewSession, *stages: InterviewStage) -> None:
        if session.stage not in stages:
            expected = ", ".join(stage.value for stage in stages)
            raise WorkflowStateError(f"expected {expected}, got {session.stage.value}")

    def _save(self, session: InterviewSession, **updates: object) -> InterviewSession:
        updated = session.model_copy(
            update={**updates, "updated_at": utc_now(), "version": session.version + 1}
        )
        self.store.save_session(updated)
        return updated


__all__ = [
    "DuplicateSubmissionError",
    "InterviewWorkflow",
    "WorkflowStateError",
]
