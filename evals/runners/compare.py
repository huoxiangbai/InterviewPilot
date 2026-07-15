from __future__ import annotations

from typing import Any


def compare_reports(baseline: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    old = {item["id"]: item for item in baseline["cases"]}
    new = {item["id"]: item for item in current["cases"]}
    improved: list[str] = []
    regressed: list[str] = []
    unchanged: list[str] = []
    for case_id in sorted(old.keys() & new.keys()):
        before, after = old[case_id], new[case_id]
        if after["score"] > before["score"] or (after["passed"] and not before["passed"]):
            improved.append(case_id)
        elif after["score"] < before["score"] or (before["passed"] and not after["passed"]):
            regressed.append(case_id)
        else:
            unchanged.append(case_id)
    return {"improved": improved, "regressed": regressed, "unchanged": unchanged, "added": sorted(new.keys() - old.keys()), "removed": sorted(old.keys() - new.keys())}
