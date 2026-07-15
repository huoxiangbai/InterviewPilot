"""Explainable first-version learning events and competency updates."""

from __future__ import annotations

from datetime import timedelta

from .models import (
    AnswerEvaluation,
    CompetencyState,
    LearningEvent,
    LearningEventResult,
    utc_now,
)


class LearningEventFactory:
    def from_evaluation(
        self, evaluation: AnswerEvaluation, *, category: str = "technical"
    ) -> LearningEvent:
        scores = evaluation.dimension_scores()
        correctness = scores["correctness"]
        completeness = scores["completeness"]
        if correctness >= 0.80 and completeness >= 0.65:
            result = LearningEventResult.CORRECT
        elif correctness >= 0.40:
            result = LearningEventResult.PARTIAL
        else:
            result = LearningEventResult.INCORRECT
        lowest = min(scores, key=scores.get)  # type: ignore[arg-type]
        error_types = {
            "correctness": "concept_error",
            "depth": "shallow_reasoning",
            "clarity": "unclear_communication",
            "practical_experience": "missing_experience_evidence",
            "completeness": "incomplete_answer",
        }
        dimension = getattr(evaluation, lowest)
        evidence = next(iter(dimension.evidence), "") or next(iter(evaluation.weaknesses), "")
        evidenced_dimensions = sum(bool(getattr(evaluation, name).evidence) for name in scores)
        return LearningEvent(
            candidate_id=evaluation.candidate_id,
            interview_session_id=evaluation.interview_session_id,
            evaluation_id=evaluation.id,
            topic=evaluation.topic,
            category=category,
            result=result,
            error_type="" if result is LearningEventResult.CORRECT else error_types[lowest],
            confidence=min(1.0, 0.55 + evidenced_dimensions * 0.09),
            evidence=evidence or "Evaluation contains no quoted evidence.",
        )


class CompetencyStateUpdater:
    """Weighted recent evidence with a low-evidence cap and spaced review."""

    RESULT_VALUE = {
        LearningEventResult.INCORRECT: 0.15,
        LearningEventResult.PARTIAL: 0.55,
        LearningEventResult.CORRECT: 0.90,
    }

    def update(self, state: CompetencyState | None, events: list[LearningEvent]) -> CompetencyState:
        if not events:
            if state is None:
                raise ValueError("at least one event is required to create a competency")
            return state
        latest = events[-1]
        if state is not None and latest.id in state.event_ids:
            return state
        previous_mastery = state.mastery_score if state is not None else 0.0
        if state is None:
            state = CompetencyState(
                candidate_id=latest.candidate_id, topic=latest.topic, category=latest.category
            )
        relevant = [event for event in events if event.topic == state.topic][-5:]
        weights = list(range(1, len(relevant) + 1))
        weighted = sum(
            (0.5 + (self.RESULT_VALUE[event.result] - 0.5) * event.confidence) * weight
            for event, weight in zip(relevant, weights)
        )
        evidence_signal = weighted / sum(weights)
        if state.evidence_count:
            update_weight = min(0.45, 0.20 + latest.confidence * 0.20 + len(relevant) * 0.03)
            mastery = previous_mastery * (1.0 - update_weight) + evidence_signal * update_weight
        else:
            update_weight = 1.0
            mastery = evidence_signal
        evidence_count = len(events)
        if evidence_count == 1:
            mastery = min(mastery, 0.50)
        elif evidence_count == 2:
            mastery = min(mastery, 0.75)
        avg_confidence = sum(event.confidence for event in relevant) / len(relevant)
        confidence = min(1.0, evidence_count / 5) * avg_confidence
        weaknesses = list(state.weaknesses)
        errors = list(state.error_patterns)
        strengths = list(state.strengths)
        if latest.result is LearningEventResult.CORRECT:
            strengths = _append_unique(strengths, f"Demonstrated {latest.topic}")
        else:
            weaknesses = _append_unique(weaknesses, latest.evidence)
            if latest.error_type:
                errors = _append_unique(errors, latest.error_type)
        interval_days = {
            LearningEventResult.INCORRECT: 1,
            LearningEventResult.PARTIAL: 3,
            LearningEventResult.CORRECT: 7 if mastery < 0.8 else 14,
        }[latest.result]
        practiced_at = latest.created_at or utc_now()
        reason = (
            f"mastery {previous_mastery:.3f} -> {mastery:.3f}; "
            f"latest={latest.result.value}, event_confidence={latest.confidence:.2f}, "
            f"evidence_count={evidence_count}, repeated_topic_evidence={len(relevant)}, "
            f"update_weight={update_weight:.2f}"
        )
        return state.model_copy(
            update={
                "mastery_score": round(mastery, 4),
                "confidence": round(confidence, 4),
                "evidence_count": evidence_count,
                "strengths": strengths[-10:],
                "weaknesses": weaknesses[-10:],
                "error_patterns": errors[-10:],
                "event_ids": [event.id for event in events],
                "last_practiced_at": practiced_at,
                "next_review_at": practiced_at + timedelta(days=interval_days),
                "last_update_reason": reason,
                "version": state.version + 1,
            }
        )


def _append_unique(values: list[str], value: str) -> list[str]:
    return values if value in values else [*values, value]


__all__ = ["CompetencyStateUpdater", "LearningEventFactory"]
