"""Versioned, structured LLM-as-a-Judge with an offline recorded mode."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class JudgeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    score: float = Field(ge=0.0, le=1.0)
    reason: str
    criteria: dict[str, bool] = Field(default_factory=dict)


class LLMJudge:
    prompt_version = "interviewpilot-judge-v1"

    def __init__(self, *, live: bool = False) -> None:
        self.live = live
        self.prompt_path = Path(__file__).parents[1] / "prompts" / "llm_judge_v1.md"

    def grade(self, case: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
        if not self.live:
            recorded = JudgeResult.model_validate(case["context"]["recorded_judge"])
            return {
                **recorded.model_dump(),
                "judge_model": case["context"].get("judge_model", "recorded-human-review"),
                "prompt_version": self.prompt_version,
                "mode": "recorded",
            }
        from deeptutor.services.llm import get_llm_client, get_llm_config

        prompt = self.prompt_path.read_text(encoding="utf-8")
        payload = {
            "input": case["input"],
            "context": {k: v for k, v in case["context"].items() if k not in {"baseline_output", "recorded_judge"}},
            "expected_behavior": case["expected_behavior"],
            "actual_output": actual,
        }
        raw = get_llm_client().complete_sync(
            json.dumps(payload, ensure_ascii=False),
            system_prompt=prompt,
            response_format={"type": "json_object"},
            temperature=0.0,
        )
        result = JudgeResult.model_validate_json(raw)
        config = get_llm_config()
        return {**result.model_dump(), "judge_model": config.model, "prompt_version": self.prompt_version, "mode": "live"}
