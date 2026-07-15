"""Schema-first resume/JD ingestion and explainable job matching."""

from __future__ import annotations

from hashlib import sha256
from typing import Any, Protocol

from pydantic import BaseModel

from .models import JobDescriptionProfile, JobMatchResult, MatchFinding, ResumeProfile
from .store import InterviewStore


class SchemaExtractor(Protocol):
    async def extract(
        self, text: str, schema: type[BaseModel], *, document_type: str
    ) -> dict[str, Any]: ...


class ResumeIngestionService:
    def __init__(self, store: InterviewStore) -> None:
        self.store = store

    async def ingest(
        self, candidate_id: str, filename: str, text: str, extractor: SchemaExtractor
    ) -> ResumeProfile:
        digest = _digest(text)
        source_ref = self.store.save_source_document(candidate_id, "resume", digest, text)
        raw = await extractor.extract(text, ResumeProfile, document_type="resume")
        raw.update(
            candidate_id=candidate_id,
            source_document_ref=source_ref,
            source_hash=digest,
        )
        model = ResumeProfile.model_validate(raw)
        self.store.save_resume(model)
        self.store.save_search_context(candidate_id, "resume", _resume_chunks(model, filename))
        return model


class JobDescriptionIngestionService:
    def __init__(self, store: InterviewStore) -> None:
        self.store = store

    async def ingest(
        self, candidate_id: str, filename: str, text: str, extractor: SchemaExtractor
    ) -> JobDescriptionProfile:
        digest = _digest(text)
        source_ref = self.store.save_source_document(candidate_id, "job-description", digest, text)
        raw = await extractor.extract(text, JobDescriptionProfile, document_type="job_description")
        raw.update(
            candidate_id=candidate_id,
            source_document_ref=source_ref,
            source_hash=digest,
        )
        model = JobDescriptionProfile.model_validate(raw)
        self.store.save_job_description(model)
        self.store.save_search_context(candidate_id, "job-description", _jd_chunks(model, filename))
        return model


class JobMatchService:
    """Transparent evidence matching; intentionally returns no percentage."""

    def match(self, resume: ResumeProfile, jd: JobDescriptionProfile) -> JobMatchResult:
        resume_skills = {_normal(skill): skill for skill in resume.technology_stack}
        strong: list[MatchFinding] = []
        partial: list[MatchFinding] = []
        missing: list[MatchFinding] = []
        for requirement in jd.must_have_skills + jd.preferred_skills:
            key = _normal(requirement)
            if key in resume_skills:
                strong.append(
                    MatchFinding(
                        requirement=requirement,
                        evidence=[resume_skills[key]],
                        explanation="The structured resume explicitly lists this skill.",
                    )
                )
                continue
            related = [skill for norm, skill in resume_skills.items() if _related(key, norm)]
            if related:
                partial.append(
                    MatchFinding(
                        requirement=requirement,
                        evidence=related,
                        explanation="Related technology is present, but direct experience is not explicit.",
                    )
                )
            else:
                missing.append(
                    MatchFinding(
                        requirement=requirement,
                        evidence=[],
                        explanation="No supporting evidence was found in the structured resume.",
                    )
                )
        risks = [f"Prepare evidence for required skill: {item.requirement}" for item in missing]
        if not resume.projects:
            risks.append("The resume has no structured project evidence for project interviews.")
        priorities = _unique([item.requirement for item in missing + partial])
        return JobMatchResult(
            strong_matches=strong,
            partial_matches=partial,
            missing_skills=missing,
            interview_risks=risks,
            priority_topics=priorities,
        )


def _digest(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()


def _normal(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


def _related(left: str, right: str) -> bool:
    return bool(left and right and (left in right or right in left))


def _unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


def _resume_chunks(model: ResumeProfile, filename: str) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = [
        {"content": model.summary, "source": filename, "metadata": {"type": "resume_summary"}},
        {
            "content": ", ".join(model.technology_stack),
            "source": filename,
            "metadata": {"type": "technology_stack"},
        },
    ]
    for project in model.projects:
        chunks.append(
            {
                "content": project.model_dump_json(),
                "source": filename,
                "metadata": {"type": "resume_project", "project": project.name},
            }
        )
    return [chunk for chunk in chunks if chunk["content"]]


def _jd_chunks(model: JobDescriptionProfile, filename: str) -> list[dict[str, Any]]:
    fields = (
        ("responsibilities", model.responsibilities),
        ("must_have_skills", model.must_have_skills),
        ("preferred_skills", model.preferred_skills),
        ("experience_requirements", model.experience_requirements),
        ("domain_requirements", model.domain_requirements),
    )
    return [
        {"content": "\n".join(values), "source": filename, "metadata": {"type": field}}
        for field, values in fields
        if values
    ]


__all__ = [
    "JobDescriptionIngestionService",
    "JobMatchService",
    "ResumeIngestionService",
    "SchemaExtractor",
]
