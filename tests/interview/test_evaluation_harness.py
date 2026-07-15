from __future__ import annotations

import argparse
import json
from pathlib import Path

from evals.runners.compare import compare_reports
from evals.runners.run import ROOT, load_cases, run


def _args(tmp_path: Path, **updates):
    values = {
        "dataset_dir": ROOT / "evals" / "datasets",
        "predictions": None,
        "baseline": None,
        "output": tmp_path / "report.json",
        "model": "recorded-agent-output",
        "temperature": 0.0,
        "seed": 42,
        "live_judge": False,
    }
    values.update(updates)
    return argparse.Namespace(**values)


def test_versioned_dataset_meets_category_minimums() -> None:
    cases = load_cases(ROOT / "evals" / "datasets")
    counts = {category: sum(case["category"] == category for case in cases) for category in {case["category"] for case in cases}}
    assert counts == {
        "tool_selection": 20,
        "interview_behavior": 20,
        "answer_evaluation": 20,
        "memory": 15,
        "rag": 15,
    }
    assert all(case["dataset_version"] for case in cases)


def test_baseline_and_regression_comparison_are_reproducible(tmp_path: Path) -> None:
    baseline = run(_args(tmp_path))
    candidate = run(
        _args(
            tmp_path,
            predictions=ROOT / "evals" / "fixtures" / "regression_predictions.jsonl",
        )
    )
    comparison = compare_reports(baseline, candidate)
    assert "rag-015" in baseline["failed_cases"]
    assert comparison["regressed"] == ["tool-002"]
    assert candidate["metrics"]["unnecessary_invocation_rate"] > 0


def test_report_json_is_serializable(tmp_path: Path) -> None:
    report = run(_args(tmp_path))
    assert json.loads(json.dumps(report))["total_cases"] == 90
