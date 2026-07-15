# InterviewPilot Evaluation Harness

This harness is intentionally separate from unit tests. Datasets are versioned JSONL and the default run replays human-reviewed, recorded Agent outputs so the baseline is deterministic and network-free.

```bash
python -m evals.runners.run --output evals/reports/baseline.json
python -m evals.runners.run \
  --predictions evals/fixtures/regression_predictions.jsonl \
  --baseline evals/reports/baseline.json \
  --output evals/reports/regression-example.json
```

Each prediction line has `{"id": "case-id", "output": {...}}`. Missing prediction IDs fall back to the recorded output, which makes small regression fixtures easy to review. Use `--live-judge` to run semantic cases through the currently configured DeepTutor model with the independent, versioned judge prompt. Live judge runs should also set `--model` to the resolved judge/subject label used for the run.

The committed regression fixture deliberately invokes RAG for a stable general-knowledge question. Its comparison report must list `tool-002` as regressed. The baseline also retains `rag-015`, a grounded-answer failure where the subject asserts a 99.99% SLA without evidence.
