"""Conditional retrieval policy and normalized evidence contract."""

from __future__ import annotations

from enum import Enum

from pydantic import Field

from .models import RAGEvidence, StrictModel


class KnowledgeSource(str, Enum):
    RESUME = "resume"
    TARGET_JD = "target_jd"
    PERSONAL_NOTES = "personal_notes"
    INTERVIEW_HISTORY = "interview_history"
    TECHNICAL_DOCUMENTATION = "technical_documentation"
    BOOKS = "books"
    INTERVIEW_MATERIAL = "interview_material"
    QUESTION_BANKS = "question_banks"


class RAGDecision(StrictModel):
    retrieve: bool
    sources: list[KnowledgeSource] = Field(default_factory=list)
    reason: str


class RAGDecisionPolicy:
    """Avoid retrieval for local dialogue reasoning and workflow control."""

    def decide(self, task_type: str, request: str) -> RAGDecision:
        normalized = f"{task_type} {request}".casefold()
        if task_type in {"follow_up", "answer_evaluation", "workflow_control"}:
            return RAGDecision(retrieve=False, reason="current turn context is sufficient")
        sources: list[KnowledgeSource] = []
        if any(
            term in normalized for term in ("resume", "project", "\u7b80\u5386", "\u9879\u76ee")
        ):
            sources.append(KnowledgeSource.RESUME)
        if any(
            term in normalized
            for term in ("job description", " jd", "jd ", "\u5c97\u4f4d\u63cf\u8ff0")
        ):
            sources.append(KnowledgeSource.TARGET_JD)
        evidence_terms = (
            "uploaded",
            "knowledge base",
            "cite",
            "\u4e0a\u4f20",
            "\u77e5\u8bc6\u5e93",
            "\u5f15\u7528",
        )
        if any(term in normalized for term in evidence_terms):
            sources.extend([KnowledgeSource.PERSONAL_NOTES, KnowledgeSource.INTERVIEW_MATERIAL])
        if task_type in {"technical_question", "learning_answer"}:
            sources.append(KnowledgeSource.TECHNICAL_DOCUMENTATION)
        sources = list(dict.fromkeys(sources))
        return RAGDecision(
            retrieve=bool(sources),
            sources=sources,
            reason="task requires source evidence"
            if sources
            else "no source-grounded lookup requested",
        )


def normalize_evidence(
    *, content: str, source: str, relevance: float, metadata: dict | None = None
) -> RAGEvidence:
    return RAGEvidence(
        content=content,
        source=source,
        relevance=max(0.0, min(1.0, relevance)),
        metadata=metadata or {},
    )


__all__ = [
    "KnowledgeSource",
    "RAGDecision",
    "RAGDecisionPolicy",
    "RAGEvidence",
    "normalize_evidence",
]
