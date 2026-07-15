"""Interview semantics layered on DeepTutor's existing three-level memory."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .models import MemoryAction, MemoryCandidate, MemoryDecision, MemoryKind

if TYPE_CHECKING:
    from deeptutor.services.memory.store import MemoryStore


class MemoryWritePolicy:
    """Deterministic gate: chat messages are candidates, never automatic memories."""

    def decide(
        self, candidate: MemoryCandidate, *, target_entry_id: str | None = None
    ) -> MemoryDecision:
        if candidate.confidence < 0.55 or candidate.importance < 0.35:
            return MemoryDecision(action=MemoryAction.IGNORE, reason="low confidence or importance")
        if candidate.long_term_value < 0.40 and candidate.repetition < 2:
            return MemoryDecision(action=MemoryAction.IGNORE, reason="insufficient long-term value")
        if candidate.contradiction >= 0.50:
            if not target_entry_id:
                return MemoryDecision(
                    action=MemoryAction.IGNORE, reason="conflict has no verified target"
                )
            if (
                candidate.confidence >= 0.75
                and candidate.confidence >= candidate.existing_confidence + 0.10
            ):
                return MemoryDecision(
                    action=MemoryAction.UPDATE,
                    reason="new evidence is materially more reliable; supersede old fact",
                    target_entry_id=target_entry_id,
                )
            return MemoryDecision(
                action=MemoryAction.IGNORE,
                reason="unresolved contradiction requires confirmation",
                target_entry_id=target_entry_id,
            )
        if target_entry_id:
            return MemoryDecision(
                action=MemoryAction.MERGE,
                reason="same logical key already exists; merge idempotently",
                target_entry_id=target_entry_id,
            )
        if candidate.novelty >= 0.45 and candidate.long_term_value >= 0.40:
            return MemoryDecision(action=MemoryAction.SAVE, reason="novel durable information")
        return MemoryDecision(
            action=MemoryAction.IGNORE, reason="does not clear the write threshold"
        )


@dataclass(frozen=True)
class MemoryWriteResult:
    decision: MemoryDecision
    accepted: bool
    entry_id: str | None = None
    reason: str = ""


class InterviewMemoryService:
    """Writes facts, episodes and learning signals without duplicating conflicts."""

    def __init__(self, store: MemoryStore | None = None) -> None:
        if store is None:
            from deeptutor.services.memory.store import MemoryStore

            store = MemoryStore()
        self.store = store
        self.policy = MemoryWritePolicy()

    async def consider(
        self,
        candidate: MemoryCandidate,
        *,
        candidate_id: str,
        session_id: str | None = None,
    ) -> MemoryWriteResult:
        layer, key, section = _destination(candidate.kind)
        document = self.store.read_doc(layer, key)
        prefix = f"[{candidate.logical_key}]"
        existing = next(
            (entry for entry in document.all_entries() if entry.text.startswith(prefix)), None
        )
        decision = self.policy.decide(
            candidate, target_entry_id=existing.id if existing is not None else None
        )
        if decision.action is MemoryAction.IGNORE:
            return MemoryWriteResult(decision=decision, accepted=False, reason=decision.reason)

        from deeptutor.services.memory.trace import TraceEvent

        event = TraceEvent.new(
            "interview",
            "memory_candidate",
            {
                "candidate_id": candidate_id,
                "kind": candidate.kind.value,
                "logical_key": candidate.logical_key,
                "source_ref": candidate.evidence_ref,
                "decision": decision.action.value,
            },
            session_id=session_id,
        )
        await self.store.emit(event)
        text = f"{prefix} {candidate.value}"[:240]

        if decision.action is MemoryAction.SAVE:
            payload = [{"op": "add", "section": section, "text": text, "refs": [event.id]}]
        else:
            if existing is None:
                return MemoryWriteResult(
                    decision=MemoryDecision(
                        action=MemoryAction.IGNORE, reason="target disappeared"
                    ),
                    accepted=False,
                    reason="target disappeared",
                )
            refs = list(dict.fromkeys([*existing.refs, event.id]))
            payload = [{"op": "edit", "target_id": existing.id, "new_text": text, "new_refs": refs}]
        report = await self.store.apply_ops_payload(layer, key, payload)
        entry_id = None
        if report.results:
            entry_id = report.results[0].entry_id or decision.target_entry_id
        return MemoryWriteResult(
            decision=decision,
            accepted=report.accepted,
            entry_id=entry_id,
            reason=report.reason,
        )


def _destination(kind: MemoryKind) -> tuple[str, str, str]:
    if kind is MemoryKind.CANDIDATE_FACT:
        return "L3", "profile", "Candidate Facts"
    if kind is MemoryKind.INTERVIEW_EPISODE:
        return "L2", "interview", "Interview Episodes"
    return "L2", "interview", "Learning Memory"


__all__ = ["InterviewMemoryService", "MemoryWritePolicy", "MemoryWriteResult"]
