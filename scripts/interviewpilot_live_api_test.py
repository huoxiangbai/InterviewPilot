"""Live InterviewPilot API smoke test using the configured real LLM provider.

This script never accepts or prints an API key. Configure DeepTutor's model
catalog first, then run it from the repository root.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any
import uuid

from fastapi import FastAPI
import httpx

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from deeptutor.api.routers.interview import router as interview_router
from deeptutor.events.event_bus import get_event_bus
from deeptutor.services.config.provider_runtime import resolve_llm_runtime_config
from deeptutor.services.memory.store import MemoryStore
from deeptutor.services.setup.init import init_user_directories


class LiveTestFailure(RuntimeError):
    pass


def _assert_status(response: httpx.Response, expected: int, label: str) -> Any:
    if response.status_code != expected:
        raise LiveTestFailure(
            f"{label}: expected HTTP {expected}, got {response.status_code}: {response.text[:1000]}"
        )
    return response.json()


def _event_names(payload: dict[str, Any]) -> list[str]:
    return [
        str((event.get("metadata") or {}).get("interview_event"))
        for event in payload.get("events", [])
        if (event.get("metadata") or {}).get("interview_event")
    ]


async def run_live_test(report_path: Path) -> dict[str, Any]:
    # The production API performs this during startup. The standalone ASGI
    # harness mirrors that startup step before constructing an Agent.
    init_user_directories()
    resolved = resolve_llm_runtime_config()
    if not resolved.api_key:
        raise LiveTestFailure("No API key is configured in DeepTutor's active LLM profile")
    if resolved.model != "deepseek-v4-flash":
        raise LiveTestFailure(f"Expected deepseek-v4-flash, got {resolved.model!r}")

    app = FastAPI()
    app.include_router(interview_router, prefix="/api/v1/interview")
    transport = httpx.ASGITransport(app=app)
    candidate_id = f"live-deepseek-{uuid.uuid4().hex[:12]}"
    timings: dict[str, float] = {}
    checks: list[dict[str, Any]] = []

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        missing = await client.get("/api/v1/interview/sessions/does-not-exist")
        checks.append({"case": "missing_session", "status": missing.status_code})
        _assert_status(missing, 404, "missing session")

        candidate = _assert_status(
            await client.put(
                f"/api/v1/interview/candidates/{candidate_id}",
                json={
                    "target_role": "Senior Java Backend Engineer",
                    "experience_level": "senior",
                    "years_of_experience": 6,
                    "technology_stack": ["Java", "JVM", "Redis", "Kafka"],
                    "target_companies": ["Global Internet Company"],
                    "resume_summary": (
                        "Six years of Java backend experience, including JVM tuning, "
                        "distributed caching and messaging systems."
                    ),
                    "interview_goals": ["Validate JVM depth", "Practice evidence-based answers"],
                    "communication_preferences": {"language": "zh", "feedback": "direct"},
                },
            ),
            200,
            "candidate update",
        )
        checks.append(
            {
                "case": "candidate_update",
                "status": 200,
                "target_role": candidate["target_role"],
            }
        )

        session = _assert_status(
            await client.post(
                "/api/v1/interview/sessions",
                json={
                    "candidate_id": candidate_id,
                    "session_type": "mock_technical",
                    "difficulty": "senior",
                    "topics": ["JVM Garbage Collection"],
                    "max_questions": 1,
                    "max_follow_ups": 1,
                    "timeout_seconds": 1200,
                },
            ),
            201,
            "session create",
        )
        session_id = session["id"]
        checks.append({"case": "session_create", "status": 201, "stage": session["stage"]})

        premature = await client.get(f"/api/v1/interview/sessions/{session_id}/result")
        _assert_status(premature, 409, "premature completed result")
        checks.append({"case": "premature_result", "status": premature.status_code})

        started_at = time.perf_counter()
        start_payload = _assert_status(
            await client.post(
                f"/api/v1/interview/sessions/{session_id}/start",
                json={"model_timeout_seconds": 180},
            ),
            200,
            "interview start",
        )
        timings["start_seconds"] = round(time.perf_counter() - started_at, 3)
        if start_payload["result"].get("workflow_stage") != "WAITING_ANSWER":
            raise LiveTestFailure(f"start did not reach WAITING_ANSWER: {start_payload['result']}")
        checks.append(
            {
                "case": "start_and_question",
                "status": 200,
                "events": _event_names(start_payload),
                "question": start_payload["result"].get("response", ""),
            }
        )

        answer_one = (
            "Minor GC mainly reclaims the young generation after allocation pressure. "
            "Objects are usually copied between Survivor spaces and promoted according to age "
            "or space pressure. Full GC commonly involves the old generation and may be caused "
            "by promotion failure, explicit System.gc, metadata pressure, or collector-specific "
            "concurrent-mode failure. In production I would verify the cause from GC logs, pause "
            "distribution, allocation rate and promotion rate instead of guessing from one pause."
        )
        answer_started = time.perf_counter()
        answer_payload = _assert_status(
            await client.post(
                f"/api/v1/interview/sessions/{session_id}/answers",
                json={
                    "submission_id": "live-answer-1",
                    "answer": answer_one,
                    "model_timeout_seconds": 180,
                },
            ),
            200,
            "first answer",
        )
        timings["first_answer_seconds"] = round(time.perf_counter() - answer_started, 3)
        checks.append(
            {
                "case": "structured_evaluation",
                "status": 200,
                "stage": answer_payload["result"].get("workflow_stage"),
                "events": _event_names(answer_payload),
                "evaluation_dimensions": sorted(
                    key
                    for key in (answer_payload["result"].get("answer_evaluation") or {})
                    if key
                    in {
                        "correctness",
                        "depth",
                        "clarity",
                        "practical_experience",
                        "completeness",
                    }
                ),
            }
        )

        state_before_replay = _assert_status(
            await client.get(f"/api/v1/interview/sessions/{session_id}"),
            200,
            "state before replay",
        )
        replay_payload = _assert_status(
            await client.post(
                f"/api/v1/interview/sessions/{session_id}/answers",
                json={
                    "submission_id": "live-answer-1",
                    "answer": answer_one,
                    "model_timeout_seconds": 180,
                },
            ),
            200,
            "duplicate answer replay",
        )
        state_after_replay = _assert_status(
            await client.get(f"/api/v1/interview/sessions/{session_id}"),
            200,
            "state after replay",
        )
        if len(state_before_replay["evaluation_ids"]) != len(state_after_replay["evaluation_ids"]):
            raise LiveTestFailure("duplicate submission created a second evaluation")
        checks.append(
            {
                "case": "duplicate_answer_idempotency",
                "status": 200,
                "idempotent_replay": replay_payload["result"].get("idempotent_replay"),
                "evaluation_count": len(state_after_replay["evaluation_ids"]),
            }
        )

        if state_after_replay["stage"] == "WAITING_ANSWER":
            follow_up_question = state_after_replay["questions"][-1]["prompt"]
            follow_up_answer = (
                "I would first distinguish the trigger from the collector name. "
                "For a real incident I would correlate the timestamp with unified GC logs, "
                "heap occupancy, promotion failure, metaspace usage and any explicit GC call. "
                "Then I would reproduce the allocation pattern and change one parameter at a "
                "time, using pause percentile and throughput as acceptance criteria."
            )
            follow_up_started = time.perf_counter()
            follow_up_payload = _assert_status(
                await client.post(
                    f"/api/v1/interview/sessions/{session_id}/answers",
                    json={
                        "submission_id": "live-answer-2",
                        "answer": follow_up_answer,
                        "model_timeout_seconds": 180,
                    },
                ),
                200,
                "follow-up answer",
            )
            timings["follow_up_seconds"] = round(time.perf_counter() - follow_up_started, 3)
            checks.append(
                {
                    "case": "follow_up",
                    "status": 200,
                    "question": follow_up_question,
                    "events": _event_names(follow_up_payload),
                }
            )

        completed = _assert_status(
            await client.get(f"/api/v1/interview/sessions/{session_id}"),
            200,
            "completed state",
        )
        if completed["stage"] != "COMPLETED":
            raise LiveTestFailure(
                f"session ended at {completed['stage']}: "
                f"{completed.get('failure_code')} {completed.get('failure_message')}"
            )
        history = _assert_status(
            await client.get(f"/api/v1/interview/sessions/{session_id}/history"),
            200,
            "session history",
        )
        result = _assert_status(
            await client.get(f"/api/v1/interview/sessions/{session_id}/result"),
            200,
            "completed result",
        )
        competency = _assert_status(
            await client.get(f"/api/v1/interview/candidates/{candidate_id}/competencies"),
            200,
            "competency list",
        )
        l2_entries = MemoryStore().read_doc("L2", "interview").all_entries()
        l3_entries = MemoryStore().read_doc("L3", "profile").all_entries()
        session_memory = [entry for entry in l2_entries if f"session:{session_id}" in entry.text]
        learning_memory = [
            entry
            for entry in l2_entries
            if entry.section == "Learning Memory" and "JVM Garbage Collection" in entry.text
        ]
        if not session_memory:
            raise LiveTestFailure("completed session has no Interview Episode in DeepTutor Memory")
        if not learning_memory:
            raise LiveTestFailure("completed session has no competency-derived Learning Memory")
        checks.extend(
            [
                {
                    "case": "completed_result",
                    "status": 200,
                    "summary": completed["summary"],
                    "memory_write_completed": completed["memory_write_completed"],
                },
                {
                    "case": "persistence_reload",
                    "question_count": len(result["session"]["questions"]),
                    "answer_count": len(result["session"]["answers"]),
                    "evaluation_count": len(history["evaluations"]),
                    "learning_event_count": len(history["learning_events"]),
                },
                {
                    "case": "competency_update",
                    "count": len(competency["competencies"]),
                    "states": competency["competencies"],
                },
                {
                    "case": "deep_tutor_memory",
                    "interview_episode_entries": len(session_memory),
                    "learning_memory_entries": len(learning_memory),
                    "interview_l2_entry_count": len(l2_entries),
                    "profile_l3_entry_count": len(l3_entries),
                },
            ]
        )

    report = {
        "run_id": uuid.uuid4().hex,
        "ran_at": datetime.now(tz=timezone.utc).isoformat(),
        "provider": {
            "binding": resolved.binding,
            "base_url": resolved.base_url,
            "model": resolved.model,
            "api_key_present": True,
        },
        "candidate_id": candidate_id,
        "session_id": session_id,
        "timings": timings,
        "checks": checks,
        "passed": True,
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return report


async def _run_with_cleanup(report_path: Path) -> dict[str, Any]:
    try:
        return await run_live_test(report_path)
    finally:
        await get_event_bus().stop()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("docs/interviewpilot/live-backend-test-report.json"),
    )
    args = parser.parse_args()
    try:
        report = asyncio.run(_run_with_cleanup(args.report))
    except Exception as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    print(
        json.dumps(
            {
                "passed": report["passed"],
                "model": report["provider"]["model"],
                "session_id": report["session_id"],
                "timings": report["timings"],
                "report": str(args.report),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
