"""Small file-backed repositories for InterviewPilot aggregate roots.

Conversation history and long-term memory deliberately remain in their
existing stores.  This repository only persists interview domain records and
references source documents rather than embedding them in every aggregate.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import threading
from typing import Any, TypeVar

from pydantic import BaseModel

from deeptutor.services.path_service import get_path_service

from .models import (
    AnswerEvaluation,
    CandidateProfile,
    CompetencyChange,
    CompetencyState,
    InterviewSession,
    JobDescriptionProfile,
    LearningEvent,
    ResumeProfile,
)

ModelT = TypeVar("ModelT", bound=BaseModel)
_SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]{1,160}$")


class InterviewStore:
    """Per-user JSON persistence with atomic replacement and typed reads."""

    def __init__(self, root: Path | None = None) -> None:
        self._explicit_root = root
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        # Resolve the active user's PathService lazily. CapabilityRegistry is a
        # process singleton, so resolving this in __init__ would pin all users
        # to whichever workspace happened to load the registry first.
        return self._explicit_root or (get_path_service().get_workspace_dir() / "interview")

    def save_candidate_profile(self, model: CandidateProfile) -> Path:
        return self._save("profiles", model.candidate_id, model)

    def load_candidate_profile(self, candidate_id: str) -> CandidateProfile | None:
        return self._load("profiles", candidate_id, CandidateProfile)

    def save_resume(self, model: ResumeProfile) -> Path:
        return self._save("resumes", model.candidate_id, model)

    def load_resume(self, candidate_id: str) -> ResumeProfile | None:
        return self._load("resumes", candidate_id, ResumeProfile)

    def save_job_description(self, model: JobDescriptionProfile) -> Path:
        return self._save("job_descriptions", model.candidate_id, model)

    def load_job_description(self, candidate_id: str) -> JobDescriptionProfile | None:
        return self._load("job_descriptions", candidate_id, JobDescriptionProfile)

    def save_session(self, model: InterviewSession) -> Path:
        return self._save("sessions", model.id, model)

    def load_session(self, session_id: str) -> InterviewSession | None:
        return self._load("sessions", session_id, InterviewSession)

    def list_sessions(self, candidate_id: str | None = None) -> list[InterviewSession]:
        sessions = self._list("sessions", InterviewSession)
        if candidate_id is not None:
            sessions = [item for item in sessions if item.candidate_id == candidate_id]
        return sorted(sessions, key=lambda item: item.updated_at, reverse=True)

    def save_evaluation(self, model: AnswerEvaluation) -> Path:
        return self._save("evaluations", model.id, model)

    def load_evaluation(self, evaluation_id: str) -> AnswerEvaluation | None:
        return self._load("evaluations", evaluation_id, AnswerEvaluation)

    def save_learning_event(self, model: LearningEvent) -> Path:
        return self._save("learning_events", model.id, model)

    def load_learning_event(self, event_id: str) -> LearningEvent | None:
        return self._load("learning_events", event_id, LearningEvent)

    def save_competency(self, model: CompetencyState) -> Path:
        key = f"{model.candidate_id}--{_slug(model.category)}--{_slug(model.topic)}"
        return self._save("competencies", key, model)

    def load_competency(
        self, candidate_id: str, topic: str, category: str = "technical"
    ) -> CompetencyState | None:
        key = f"{candidate_id}--{_slug(category)}--{_slug(topic)}"
        return self._load("competencies", key, CompetencyState)

    def list_competencies(self, candidate_id: str) -> list[CompetencyState]:
        states = [
            item
            for item in self._list("competencies", CompetencyState)
            if item.candidate_id == candidate_id
        ]
        return sorted(states, key=lambda item: (item.category, item.topic))

    def save_competency_change(self, model: CompetencyChange) -> Path:
        return self._save("competency_changes", model.id, model)

    def load_competency_change(self, change_id: str) -> CompetencyChange | None:
        return self._load("competency_changes", change_id, CompetencyChange)

    def session_history(self, session: InterviewSession) -> dict[str, Any]:
        evaluations = [
            item.model_dump(mode="json")
            for evaluation_id in session.evaluation_ids
            if (item := self.load_evaluation(evaluation_id)) is not None
        ]
        learning_events = [
            item.model_dump(mode="json")
            for event_id in session.learning_event_ids
            if (item := self.load_learning_event(event_id)) is not None
        ]
        competency_changes = [
            item.model_dump(mode="json")
            for change_id in session.competency_change_ids
            if (item := self.load_competency_change(change_id)) is not None
        ]
        return {
            "session": session.model_dump(mode="json"),
            "evaluations": evaluations,
            "learning_events": learning_events,
            "competency_changes": competency_changes,
        }

    def save_source_document(
        self, candidate_id: str, kind: str, source_hash: str, text: str
    ) -> str:
        candidate_id = _safe(candidate_id)
        kind = _safe(kind)
        source_hash = _safe(source_hash)
        relative = Path("sources") / candidate_id / kind / f"{source_hash}.txt"
        self._atomic_write(self.root / relative, text)
        return relative.as_posix()

    def save_search_context(
        self, candidate_id: str, kind: str, chunks: list[dict[str, Any]]
    ) -> Path:
        key = f"{_safe(candidate_id)}--{_safe(kind)}"
        return self._save_json("search", key, {"chunks": chunks})

    def _save(self, namespace: str, key: str, model: BaseModel) -> Path:
        return self._save_json(namespace, key, model.model_dump(mode="json"))

    def _save_json(self, namespace: str, key: str, value: dict[str, Any]) -> Path:
        path = self.root / _safe(namespace) / f"{_safe(key)}.json"
        body = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        self._atomic_write(path, body)
        return path

    def _load(self, namespace: str, key: str, model_type: type[ModelT]) -> ModelT | None:
        path = self.root / _safe(namespace) / f"{_safe(key)}.json"
        if not path.exists():
            return None
        return model_type.model_validate_json(path.read_text(encoding="utf-8"))

    def _list(self, namespace: str, model_type: type[ModelT]) -> list[ModelT]:
        directory = self.root / _safe(namespace)
        if not directory.exists():
            return []
        models: list[ModelT] = []
        for path in directory.glob("*.json"):
            models.append(model_type.model_validate_json(path.read_text(encoding="utf-8")))
        return models

    def _atomic_write(self, path: Path, body: str) -> None:
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_text(body, encoding="utf-8")
            temporary.replace(path)


def _safe(value: str) -> str:
    if not _SAFE_ID.fullmatch(value):
        raise ValueError(f"unsafe storage identifier: {value!r}")
    return value


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")
    return (slug or "unknown")[:80]


__all__ = ["InterviewStore"]
