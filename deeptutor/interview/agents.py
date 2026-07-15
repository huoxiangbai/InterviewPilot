"""Narrow structured-output LLM decisions used by interview workflows."""

from __future__ import annotations

import asyncio
import json
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from deeptutor.agents.base_agent import BaseAgent
from deeptutor.agents.math_animator.utils import extract_json_object

from .models import (
    AnswerEvaluation,
    CandidateProfile,
    CompetencyState,
    FollowUpDecision,
    InterviewAnswer,
    InterviewQuestion,
    InterviewSession,
    MemoryExtraction,
    QuestionDecision,
    SessionSummary,
)

OutputT = TypeVar("OutputT", bound=BaseModel)


class StructuredOutputError(RuntimeError):
    def __init__(self, stage: str, reason: str, raw_preview: str = "") -> None:
        super().__init__(f"structured output failed at {stage}: {reason}")
        self.stage = stage
        self.reason = reason
        self.raw_preview = raw_preview


class ModelDecisionTimeout(RuntimeError):
    def __init__(self, stage: str, timeout_seconds: float) -> None:
        super().__init__(f"model timed out at {stage} after {timeout_seconds:g}s")
        self.stage = stage
        self.timeout_seconds = timeout_seconds


class InterviewDecisionAgent(BaseAgent):
    """LLM generates content and judgments; workflow code owns transitions."""

    def __init__(
        self,
        *,
        language: str = "zh",
        decision_timeout_seconds: float = 90.0,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            module_name="chat",
            agent_name="interview_decision_agent",
            language=language,
            **kwargs,
        )
        self.decision_timeout_seconds = decision_timeout_seconds

    async def process(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("Use a typed decision method")

    async def generate_question(
        self,
        session: InterviewSession,
        *,
        instruction: str = "",
        candidate_profile: CandidateProfile | None = None,
        competency_states: list[CompetencyState] | None = None,
    ) -> QuestionDecision:
        prompt = {
            "session_type": session.session_type,
            "target_role": session.target_role,
            "difficulty": session.difficulty,
            "topics": session.topics,
            "questions_already_asked": [q.prompt for q in session.questions],
            "instruction": instruction,
            "candidate_profile": (
                candidate_profile.model_dump(mode="json") if candidate_profile else None
            ),
            "competency_states": [
                state.model_dump(mode="json") for state in (competency_states or [])
            ],
        }
        return await self._structured(
            "Generate exactly one main interview question. Do not reveal its answer.\n"
            + json.dumps(prompt, ensure_ascii=False),
            QuestionDecision,
            stage="question_generation",
        )

    async def evaluate_answer(
        self,
        session: InterviewSession,
        question: InterviewQuestion,
        answer: InterviewAnswer,
    ) -> AnswerEvaluation:
        output = await self._structured(
            "Evaluate only the supplied answer. Every dimension needs score (0..1), "
            "quoted/paraphrased evidence, and explanation. Do not emit an overall score.\n"
            + json.dumps(
                {
                    "candidate_id": session.candidate_id,
                    "interview_session_id": session.id,
                    "question_id": question.id,
                    "answer_id": answer.id,
                    "topic": question.topic,
                    "question": question.prompt,
                    "answer": answer.content,
                },
                ensure_ascii=False,
            ),
            AnswerEvaluation,
            stage="answer_evaluation",
        )
        return output.model_copy(
            update={
                "candidate_id": session.candidate_id,
                "interview_session_id": session.id,
                "question_id": question.id,
                "answer_id": answer.id,
                "topic": question.topic,
            }
        )

    async def decide_follow_up(
        self, session: InterviewSession, evaluation: AnswerEvaluation
    ) -> FollowUpDecision:
        return await self._structured(
            "Choose FOLLOW_UP, NEXT_TOPIC, or FINISH. Prefer a follow-up only when it "
            "can resolve a concrete gap; the application will enforce limits.\n"
            + json.dumps(
                {
                    "questions": session.question_count,
                    "follow_ups": session.follow_up_count,
                    "evaluation": evaluation.model_dump(mode="json"),
                },
                ensure_ascii=False,
            ),
            FollowUpDecision,
            stage="follow_up_decision",
        )

    async def summarize(self, session: InterviewSession) -> SessionSummary:
        return await self._structured(
            "Summarize the interview with evidence-oriented strengths, priority topics, "
            "and concrete next steps.\n" + session.model_dump_json(),
            SessionSummary,
            stage="session_summary",
        )

    async def extract_memories(
        self,
        session: InterviewSession,
        summary: SessionSummary,
        competency_states: list[CompetencyState],
    ) -> MemoryExtraction:
        return await self._structured(
            "Extract only durable interview memories. Do not save greetings, one-off wording, "
            "or raw chat. Candidate facts require explicit evidence; learning memories require "
            "evaluated performance. Return an empty candidates list when nothing qualifies.\n"
            + json.dumps(
                {
                    "candidate_id": session.candidate_id,
                    "session_id": session.id,
                    "summary": summary.model_dump(mode="json"),
                    "competencies": [state.model_dump(mode="json") for state in competency_states],
                },
                ensure_ascii=False,
            ),
            MemoryExtraction,
            stage="memory_extraction",
        )

    async def _structured(self, prompt: str, output_type: type[OutputT], *, stage: str) -> OutputT:
        schema = output_type.model_json_schema(mode="validation")
        system = (
            "You are an interview-coach decision component. Return one JSON object only, "
            "strictly matching this schema:\n" + json.dumps(schema, ensure_ascii=False)
        )
        try:
            response = await asyncio.wait_for(
                self.call_llm(
                    user_prompt=prompt,
                    system_prompt=system,
                    response_format={"type": "json_object"},
                    temperature=0.2,
                    stage=stage,
                ),
                timeout=self.decision_timeout_seconds,
            )
        except asyncio.TimeoutError as exc:
            raise ModelDecisionTimeout(stage, self.decision_timeout_seconds) from exc
        try:
            payload = extract_json_object(response)
            return output_type.model_validate(payload)
        except (json.JSONDecodeError, TypeError, ValidationError, ValueError) as exc:
            raise StructuredOutputError(stage, str(exc), response[:1000]) from exc


class LLMSchemaExtractor:
    """Adapter used by resume/JD ingestion; Pydantic remains the final gate."""

    def __init__(self, agent: InterviewDecisionAgent) -> None:
        self.agent = agent

    async def extract(
        self, text: str, schema: type[BaseModel], *, document_type: str
    ) -> dict[str, Any]:
        response = await self.agent.call_llm(
            user_prompt=(
                f"Extract only facts supported by this {document_type}. "
                "Use empty values when absent. Metadata fields may be placeholders; "
                "the ingestion service overwrites them.\n" + text
            ),
            system_prompt=(
                "Return one JSON object matching this extraction schema:\n"
                + json.dumps(schema.model_json_schema(mode="validation"), ensure_ascii=False)
            ),
            response_format={"type": "json_object"},
            temperature=0.1,
            stage=f"{document_type}_extraction",
        )
        return extract_json_object(response)


__all__ = [
    "InterviewDecisionAgent",
    "LLMSchemaExtractor",
    "ModelDecisionTimeout",
    "StructuredOutputError",
]
