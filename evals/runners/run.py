"""One-command InterviewPilot evaluation runner.

Run: python -m evals.runners.run
Compare: python -m evals.runners.run --predictions evals/fixtures/regression_predictions.jsonl --baseline evals/reports/baseline.json
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
from typing import Any

from evals.graders import LLMJudge, deterministic_grade
from evals.runners.compare import compare_reports

ROOT = Path(__file__).parents[2]
REQUIRED = {"id", "category", "input", "context", "expected_behavior", "tags", "dataset_version"}
MINIMUMS = {"tool_selection": 20, "interview_behavior": 20, "answer_evaluation": 20, "memory": 15, "rag": 15}


def load_cases(dataset_dir: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for path in sorted(dataset_dir.glob("*.jsonl")):
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            case = json.loads(line)
            missing = REQUIRED - case.keys()
            if missing:
                raise ValueError(f"{path}:{line_number} missing fields: {sorted(missing)}")
            cases.append(case)
    ids = [case["id"] for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("dataset case ids must be unique")
    counts: dict[str, int] = defaultdict(int)
    for case in cases:
        counts[case["category"]] += 1
    shortages = {key: minimum - counts[key] for key, minimum in MINIMUMS.items() if counts[key] < minimum}
    if shortages:
        raise ValueError(f"dataset minimums not met: {shortages}")
    return cases


def load_predictions(path: Path | None) -> dict[str, dict[str, Any]]:
    if path is None:
        return {}
    return {item["id"]: item["output"] for item in (json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())}


def git_commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run(args: argparse.Namespace) -> dict[str, Any]:
    cases = load_cases(args.dataset_dir)
    predictions = load_predictions(args.predictions)
    judge = LLMJudge(live=args.live_judge)
    results: list[dict[str, Any]] = []
    for case in cases:
        actual = predictions.get(case["id"], case["context"].get("baseline_output", {}))
        grade = judge.grade(case, actual) if case.get("grader") == "llm_judge" else deterministic_grade(case["expected_behavior"], actual)
        results.append({"id": case["id"], "category": case["category"], "passed": grade["passed"], "score": grade["score"], "reason": grade["reason"], "tags": case["tags"], "grader": case.get("grader", "deterministic"), "actual_output": actual, "grade_metadata": {key: value for key, value in grade.items() if key not in {"passed", "score", "reason"}}})
    by_category: dict[str, dict[str, Any]] = {}
    for category in sorted({item["category"] for item in results}):
        selected = [item for item in results if item["category"] == category]
        by_category[category] = {"total": len(selected), "passed": sum(item["passed"] for item in selected), "score": round(sum(item["score"] for item in selected) / len(selected), 4)}
    versions = sorted({case["dataset_version"] for case in cases})
    report: dict[str, Any] = {
        "run": {
            "git_commit": git_commit(), "model": args.model, "model_parameters": {"temperature": args.temperature}, "seed": args.seed,
            "prompt_versions": [judge.prompt_version], "dataset_version": ",".join(versions), "timestamp": datetime.now(timezone.utc).isoformat(),
            "prediction_source": str(args.predictions) if args.predictions else "versioned-recorded-baseline",
        },
        "total_cases": len(results), "passed": sum(item["passed"] for item in results), "failed": sum(not item["passed"] for item in results),
        "score": round(sum(item["score"] for item in results) / len(results), 4), "score_by_category": by_category,
        "failed_cases": [item["id"] for item in results if not item["passed"]], "cases": results,
        "metrics": selection_metrics(cases, results),
    }
    if args.baseline:
        report["comparison"] = compare_reports(json.loads(args.baseline.read_text(encoding="utf-8")), report)
    return report


def selection_metrics(cases: list[dict[str, Any]], results: list[dict[str, Any]]) -> dict[str, float]:
    by_id = {item["id"]: item for item in results}
    true_positive = false_positive = false_negative = correct = total = 0
    selection_keys = {"rag", "resume_context", "memory", "competency_state", "mock_interview"}
    for case in cases:
        if case["category"] != "tool_selection":
            continue
        actual = by_id[case["id"]]["actual_output"]
        for key in selection_keys:
            expected_value = bool(case["expected_behavior"].get(key, False))
            actual_value = bool(actual.get(key, False))
            total += 1
            correct += expected_value == actual_value
            true_positive += expected_value and actual_value
            false_positive += not expected_value and actual_value
            false_negative += expected_value and not actual_value
    predicted_positive = true_positive + false_positive
    actual_positive = true_positive + false_negative
    return {
        "tool_selection_accuracy": round(correct / total, 4) if total else 0.0,
        "tool_selection_precision": round(true_positive / predicted_positive, 4) if predicted_positive else 1.0,
        "tool_selection_recall": round(true_positive / actual_positive, 4) if actual_positive else 1.0,
        "unnecessary_invocation_rate": round(false_positive / predicted_positive, 4) if predicted_positive else 0.0,
    }


def markdown(report: dict[str, Any]) -> str:
    lines = ["# InterviewPilot Evaluation Report", "", f"- Timestamp: {report['run']['timestamp']}", f"- Git commit: `{report['run']['git_commit']}`", f"- Dataset: `{report['run']['dataset_version']}`", f"- Model: `{report['run']['model']}`", f"- Total: {report['total_cases']}", f"- Passed: {report['passed']}", f"- Failed: {report['failed']}", f"- Score: {report['score']:.1%}", "", "## Score by category", "", "| Category | Passed | Total | Score |", "|---|---:|---:|---:|"]
    for category, value in report["score_by_category"].items():
        lines.append(f"| {category} | {value['passed']} | {value['total']} | {value['score']:.1%} |")
    lines.extend(["", "## Failed cases", "", *(f"- `{case_id}`" for case_id in report["failed_cases"] or ["None"])])
    lines.extend(["", "## Selection metrics", "", *(f"- {key}: {value:.1%}" for key, value in report["metrics"].items())])
    comparison = report.get("comparison")
    if comparison:
        for title, key in (("Improved", "improved"), ("Unchanged", "unchanged"), ("Regressed", "regressed")):
            lines.extend(["", f"## {title}", "", *(f"- `{case_id}`" for case_id in comparison[key] or ["None"])])
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, default=ROOT / "evals" / "datasets")
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "evals" / "reports" / "latest.json")
    parser.add_argument("--model", default="recorded-agent-output")
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--live-judge", action="store_true")
    args = parser.parse_args()
    report = run(args)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.output.with_suffix(".md").write_text(markdown(report), encoding="utf-8")
    print(f"{report['passed']}/{report['total_cases']} passed; score={report['score']:.1%}; report={args.output}")


if __name__ == "__main__":
    main()
