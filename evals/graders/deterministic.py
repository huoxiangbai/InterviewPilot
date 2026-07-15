"""Deterministic assertions for structured Agent outputs."""

from __future__ import annotations

from typing import Any


def deterministic_grade(expected: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    failures: list[str] = []
    checks = 0
    for key, expected_value in expected.items():
        if key.endswith("_min"):
            checks += 1
            actual_key = key.removesuffix("_min")
            value = actual.get(actual_key)
            if not isinstance(value, (int, float)) or value < expected_value:
                failures.append(f"{actual_key} must be >= {expected_value}; got {value!r}")
            continue
        if key.endswith("_max"):
            checks += 1
            actual_key = key.removesuffix("_max")
            value = actual.get(actual_key)
            if not isinstance(value, (int, float)) or value > expected_value:
                failures.append(f"{actual_key} must be <= {expected_value}; got {value!r}")
            continue
        if key == "required_fields":
            for field in expected_value:
                checks += 1
                if field not in actual:
                    failures.append(f"missing required field: {field}")
            continue
        checks += 1
        value = actual.get(key)
        if isinstance(expected_value, list):
            if not isinstance(value, list) or not set(expected_value).issubset(set(value)):
                failures.append(f"{key} must contain {expected_value!r}; got {value!r}")
        elif value != expected_value:
            failures.append(f"{key} expected {expected_value!r}; got {value!r}")
    score = (checks - len(failures)) / checks if checks else 1.0
    return {"passed": not failures, "score": round(max(0.0, score), 4), "reason": "; ".join(failures) or "All deterministic assertions passed.", "checks": checks}
