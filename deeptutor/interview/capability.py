"""Mock interview capability: structured LLM decisions inside a hard workflow."""

from __future__ import annotations

from typing import Any
import uuid

from deeptutor.agents._shared.capability_result import emit_capability_result
from deeptutor.core.capability_protocol import BaseCapability, CapabilityManifest
from deeptutor.core.context import UnifiedContext
from deeptutor.core.stream_bus import StreamBus

from .agents import InterviewDecisionAgent, ModelDecisionTimeout, StructuredOutputError
from .learning import CompetencyStateUpdater, LearningEventFactory
from .memory import InterviewMemoryService
from .models import (
    CompetencyChange,
    CompetencyState,
    FollowUpAction,
    InterviewSession,
    InterviewStage,
    MemoryCandidate,
    MemoryKind,
)
from .request_config import MockInterviewRequestConfig
from .store import InterviewStore
from .workflow import InterviewWorkflow, WorkflowStateError


class MockInterviewCapability(BaseCapability):
    manifest = CapabilityManifest(
        name="mock_interview",
        description=(
            "Stateful mock interview with bounded questions, follow-ups and structured evaluation."
        ),
        stages=[
            "introduction",
            "asking",
            "evaluating",
            "follow_up_decision",
            "summary",
            "update_competency",
            "memory",
        ],
        # Candidate context, RAG, competency updates, and memory writes are
        # typed domain services called directly by this hard workflow. They
        # are not LLM-selectable ToolRegistry entries and therefore must not
        # be advertised as ``tools_used`` (startup validates every name).
        tools_used=[],
        cli_aliases=["mock-interview"],
        request_schema=MockInterviewRequestConfig.model_json_schema(mode="validation"),
    )

    def __init__(
        self,
        *,
        store: InterviewStore | None = None,
        agent: InterviewDecisionAgent | None = None,
        memory_service: InterviewMemoryService | None = None,
    ) -> None:
        self.store = store or InterviewStore()
        self.agent = agent
        self.memory_service = memory_service
        self.workflow = InterviewWorkflow(self.store)
        self.event_factory = LearningEventFactory()
        self.competency_updater = CompetencyStateUpdater()

    async def run(self, context: UnifiedContext, stream: StreamBus) -> None:
        config = MockInterviewRequestConfig.model_validate(context.config_overrides or {})
        session_id = (
            config.interview_session_id
            or str(context.metadata.get("interview_session_id") or "")
            or uuid.uuid4().hex
        )
        agent = self.agent or InterviewDecisionAgent(
            language=context.language,
            decision_timeout_seconds=config.model_timeout_seconds,
        )
        try:
            await self._run(context, stream, config, session_id, agent)
        except Exception as exc:
            session = self.store.load_session(session_id)
            if session is not None and session.stage is not InterviewStage.COMPLETED:
                code = _failure_code(exc)
                failed = self.workflow.mark_failed(session, code=code, message=str(exc))
                await self._event(
                    stream,
                    "interview.session.failed",
                    failed,
                    {"code": code, "message": str(exc), "failed_stage": failed.failure_stage},
                )
            raise

    async def _run(
        self,
        context: UnifiedContext,
        stream: StreamBus,
        config: MockInterviewRequestConfig,
        session_id: str,
        agent: InterviewDecisionAgent,
    ) -> None:
        session = self.store.load_session(session_id)
        candidate_id = session.candidate_id if session is not None else config.candidate_id
        profile = self.store.load_candidate_profile(candidate_id)
        competencies = self.store.list_competencies(candidate_id)
        if session is None:
            session = self.workflow.create(
                session_id=session_id,
                candidate_id=config.candidate_id,
                conversation_session_id=context.session_id,
                session_type=config.session_type,
                target_role=config.target_role or (profile.target_role if profile else ""),
                difficulty=config.difficulty,
                topics=config.topics,
                max_questions=config.max_questions,
                max_follow_ups=config.max_follow_ups,
                timeout_seconds=config.timeout_seconds,
            )

        if session.stage is InterviewStage.CREATED:
            async with stream.stage("introduction", source=self.name):
                session = self.workflow.introduce(session)
                await self._event(stream, "interview.session.started", session)
                await stream.content(
                    "面试开始。我会一次提出一个主要问题，并根据你的回答决定是否追问。",
                    source=self.name,
                    stage="introduction",
                )
            async with stream.stage("asking", source=self.name):
                decision = await agent.generate_question(
                    session,
                    candidate_profile=profile,
                    competency_states=competencies,
                )
                session, question = self.workflow.ask_main(session, decision)
                await self._event(
                    stream,
                    "interview.question.created",
                    session,
                    {"question": question.model_dump(mode="json")},
                )
                await stream.content(question.prompt, source=self.name, stage="asking")
            await self._emit_state(stream, session, response=question.prompt)
            return

        if session.stage is InterviewStage.COMPLETED:
            await stream.content(session.summary, source=self.name, stage="summary")
            await self._emit_state(
                stream, session, response=session.summary, extra={"idempotent_replay": True}
            )
            return
        if session.stage is InterviewStage.FAILED:
            raise WorkflowStateError(
                f"session {session.id} failed at {session.failure_stage}: "
                f"{session.failure_code}: {session.failure_message}"
            )

        submission_id = config.answer_submission_id.strip()
        if not submission_id:
            raise WorkflowStateError("answer_submission_id is required when submitting an answer")
        duplicate = next(
            (answer for answer in session.answers if answer.submission_id == submission_id), None
        )
        if duplicate is not None:
            response = session.questions[-1].prompt if session.questions else session.summary
            await self._emit_state(
                stream,
                session,
                response=response,
                extra={"idempotent_replay": True, "answer_id": duplicate.id},
            )
            return
        if session.stage is not InterviewStage.WAITING_ANSWER:
            raise WorkflowStateError(
                f"session {session.id} cannot accept an answer in {session.stage.value}"
            )

        question = session.questions[-1]
        session, answer = self.workflow.record_answer(
            session, context.user_message, submission_id=submission_id
        )
        await self._event(
            stream,
            "interview.answer.received",
            session,
            {"answer_id": answer.id, "question_id": question.id},
        )
        async with stream.stage("evaluating", source=self.name):
            evaluation = await agent.evaluate_answer(session, question, answer)
            self.store.save_evaluation(evaluation)
            session = self.workflow.record_evaluation(session, evaluation)
            await self._event(
                stream,
                "interview.evaluation.completed",
                session,
                {"evaluation": evaluation.model_dump(mode="json")},
            )

        learning_event = self.event_factory.from_evaluation(evaluation)
        self.store.save_learning_event(learning_event)
        session = self.workflow.attach_learning_event(session, learning_event.id)
        competency, competency_change = self._update_competency(learning_event)
        session = self.workflow.attach_competency_change(session, competency_change.id)
        await self._event(
            stream,
            "competency.updated",
            session,
            {
                "competency": competency.model_dump(mode="json"),
                "change": competency_change.model_dump(mode="json"),
            },
        )

        async with stream.stage("follow_up_decision", source=self.name):
            follow_up = self.workflow.enforce_decision(
                session, await agent.decide_follow_up(session, evaluation)
            )
        if follow_up.action is FollowUpAction.FOLLOW_UP:
            session, next_question = self.workflow.ask_follow_up(
                session, follow_up.follow_up_question
            )
            await self._event(
                stream,
                "interview.follow_up.created",
                session,
                {"question": next_question.model_dump(mode="json")},
            )
            await stream.content(next_question.prompt, source=self.name, stage="asking")
            response = next_question.prompt
        elif follow_up.action is FollowUpAction.NEXT_TOPIC:
            decision = await agent.generate_question(
                session,
                instruction=follow_up.reason,
                candidate_profile=profile,
                competency_states=self.store.list_competencies(session.candidate_id),
            )
            session, next_question = self.workflow.ask_main(session, decision)
            await self._event(
                stream,
                "interview.question.created",
                session,
                {"question": next_question.model_dump(mode="json")},
            )
            await stream.content(next_question.prompt, source=self.name, stage="asking")
            response = next_question.prompt
        else:
            session, response = await self._complete_session(session, agent, stream)

        await self._emit_state(
            stream,
            session,
            response=response,
            extra={
                "answer_evaluation": evaluation.model_dump(mode="json"),
                "competency_state": competency.model_dump(mode="json"),
            },
        )

    def _update_competency(
        self, learning_event
    ) -> tuple[CompetencyState, CompetencyChange]:
        existing = self.store.load_competency(
            learning_event.candidate_id, learning_event.topic, learning_event.category
        )
        prior_events = [
            loaded
            for event_id in (existing.event_ids if existing else [])
            if (loaded := self.store.load_learning_event(event_id)) is not None
        ]
        competency = self.competency_updater.update(existing, [*prior_events, learning_event])
        self.store.save_competency(competency)
        change = CompetencyChange(
            candidate_id=learning_event.candidate_id,
            interview_session_id=learning_event.interview_session_id,
            learning_event_id=learning_event.id,
            topic=learning_event.topic,
            category=learning_event.category,
            mastery_before=existing.mastery_score if existing else 0.0,
            mastery_after=competency.mastery_score,
            confidence_before=existing.confidence if existing else 0.0,
            confidence_after=competency.confidence,
            evidence_count_before=existing.evidence_count if existing else 0,
            evidence_count_after=competency.evidence_count,
            reason=competency.last_update_reason,
            changed_at=learning_event.created_at,
        )
        self.store.save_competency_change(change)
        return competency, change

    async def _complete_session(
        self,
        session: InterviewSession,
        agent: InterviewDecisionAgent,
        stream: StreamBus,
    ) -> tuple[InterviewSession, str]:
        session = self.workflow.begin_summary(session)
        async with stream.stage("summary", source=self.name):
            summary = await agent.summarize(session)
            competencies = self.store.list_competencies(session.candidate_id)
            extraction = await agent.extract_memories(session, summary, competencies)
            memory_service = self.memory_service or InterviewMemoryService()
            entry_ids: list[str] = []
            candidates = [
                MemoryCandidate(
                    kind=MemoryKind.INTERVIEW_EPISODE,
                    logical_key=f"session:{session.id}",
                    value=summary.summary,
                    evidence_ref=f"interview:{session.id}",
                    importance=0.85,
                    confidence=0.95,
                    novelty=0.90,
                    repetition=1,
                    contradiction=0.0,
                    long_term_value=0.80,
                )
            ]
            session_event_ids = set(session.learning_event_ids)
            for state in competencies:
                if not session_event_ids.intersection(state.event_ids):
                    continue
                weakness = state.weaknesses[-1] if state.weaknesses else "needs further evidence"
                candidates.append(
                    MemoryCandidate(
                        kind=MemoryKind.LEARNING_MEMORY,
                        logical_key=f"competency:{state.category}:{state.topic}",
                        value=f"{state.topic}: {weakness}",
                        evidence_ref=f"interview:{session.id}",
                        importance=0.80,
                        confidence=max(0.75, state.confidence),
                        novelty=0.70,
                        repetition=max(1, state.evidence_count),
                        contradiction=0.0,
                        long_term_value=0.85,
                    )
                )
            candidates.extend(
                MemoryCandidate(
                    kind=item.kind,
                    logical_key=item.logical_key,
                    value=item.value,
                    evidence_ref=f"interview:{session.id}",
                    importance=item.importance,
                    confidence=item.confidence,
                    novelty=0.70,
                    repetition=1,
                    contradiction=0.0,
                    long_term_value=item.long_term_value,
                )
                for item in extraction.candidates
                if _allow_extracted_memory(item.kind, item.logical_key)
            )
            for candidate in candidates:
                result = await memory_service.consider(
                    candidate,
                    candidate_id=session.candidate_id,
                    session_id=session.id,
                )
                if result.accepted and result.entry_id:
                    entry_ids.append(result.entry_id)
            session = self.workflow.mark_memory_written(session, entry_ids)
            session = self.workflow.finish(session, summary)
            await stream.content(summary.summary, source=self.name, stage="summary")
            await self._event(
                stream,
                "interview.session.completed",
                session,
                {
                    "summary": summary.model_dump(mode="json"),
                    "memory_entry_ids": session.memory_entry_ids,
                },
            )
            return session, summary.summary

    async def _event(
        self,
        stream: StreamBus,
        event_name: str,
        session: InterviewSession,
        payload: dict[str, Any] | None = None,
    ) -> None:
        await stream.observation(
            event_name,
            source=self.name,
            stage=session.stage.value.lower(),
            metadata={
                "interview_event": event_name,
                "interview_session_id": session.id,
                "candidate_id": session.candidate_id,
                **(payload or {}),
            },
        )

    async def _emit_state(
        self,
        stream: StreamBus,
        session: InterviewSession,
        *,
        response: str,
        extra: dict[str, Any] | None = None,
    ) -> None:
        await emit_capability_result(
            stream,
            {
                "response": response,
                "interview_session_id": session.id,
                "workflow_stage": session.stage.value,
                "question_count": session.question_count,
                "follow_up_count": session.follow_up_count,
                **(extra or {}),
            },
            source=self.name,
        )


def _failure_code(exc: Exception) -> str:
    if isinstance(exc, ModelDecisionTimeout):
        return "MODEL_TIMEOUT"
    if isinstance(exc, StructuredOutputError):
        return "STRUCTURED_OUTPUT_INVALID"
    if isinstance(exc, WorkflowStateError):
        return "INVALID_WORKFLOW_STATE"
    return "CAPABILITY_FAILURE"


def _allow_extracted_memory(kind: MemoryKind, logical_key: str) -> bool:
    if kind is not MemoryKind.CANDIDATE_FACT:
        return True
    normalized = logical_key.casefold().replace("-", "_")
    stable_fact_prefixes = (
        "target_role",
        "experience_level",
        "years_of_experience",
        "technology_stack",
        "target_company",
        "career_goal",
        "communication_preference",
    )
    return normalized.startswith(stable_fact_prefixes)


__all__ = ["MockInterviewCapability"]
