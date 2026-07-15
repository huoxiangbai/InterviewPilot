# InterviewPilot Production Readiness Audit

Audit date: 2026-07-15. Scope is the InterviewPilot vertical slice and its direct DeepTutor dependencies; this is not a request to redesign all DeepTutor infrastructure.

## Release decision

InterviewPilot is suitable for a controlled authenticated beta after adding an API-level rate limiter and operational alerts. The product data loop, session recovery, model timeout, structured validation, file limits, per-user storage, and repeatable evaluation baseline are implemented. Public internet launch remains blocked by the rate-limit and observability items below.

## Control matrix

| Area | Status | Evidence / current behavior | Required follow-up |
|---|---|---|---|
| Logging | Ready for beta | Central logging is configured in `deeptutor/api/main.py`; Interview failures persist a bounded error code/message/stage and non-200 HTTP requests are logged. LLM prompts are not emitted at normal log level. | Add dashboards and alerts for `MODEL_TIMEOUT`, `STRUCTURED_OUTPUT_INVALID`, and `CAPABILITY_FAILURE`. |
| Tracing | Partial | `BaseAgent.call_llm` emits running/complete/error trace events with stage, model, and duration. Interview workflow emits named stream observations for session, answer, evaluation, competency, and completion events. | Propagate a request/turn correlation ID into REST-triggered interviews and export traces to the production telemetry backend. |
| Token usage | Partial | All Interview LLM calls pass through `BaseAgent`, which records shared `LLMStats`; capability result plumbing supports `cost_summary`. | Attach a per-interview `UsageTracker` to the result and persist stage-level token totals for cost attribution. |
| Latency | Partial | LLM traces include call duration and the stream is replayable. The client has bounded connect and overall turn timeouts. | Emit p50/p95/p99 metrics by interview stage and alert on end-to-end latency. |
| Model timeout | Ready | `InterviewDecisionAgent` wraps every structured decision in `asyncio.wait_for`; request bounds are 1–300 seconds and failure state is persisted as `MODEL_TIMEOUT`. | Tune the default from production measurements. |
| Retry | Ready with caution | DeepTutor's LLM factory receives configured `max_retries`; answer submission IDs make client retries idempotent and completed replay is read-only. | Restrict retries for non-retryable structured validation errors and monitor provider retry amplification. |
| Rate limit | Blocker for public launch | Provider errors are normalized, but the Interview REST and WebSocket entry points do not enforce a per-user request/concurrency budget. | Add per-user concurrent-turn and requests/minute limits at the API boundary; return `429` with retry guidance. |
| Input validation | Ready | Pydantic request models forbid extra keys, bound counts/timeouts, reject empty answers, validate scores and workflow transitions, and sanitize storage identifiers. | Add maximum answer text length based on model context budget. |
| File upload validation | Ready for beta | Resume upload accepts only TXT/Markdown/PDF/DOCX, reads at most 8 MB + 1 byte, caps extracted text at 120k characters, and maps extraction errors to 422. Source files are referenced rather than copied into aggregates. | Add malware scanning and MIME/magic-byte verification before public launch. |
| Secret handling | Ready | Model/provider secrets use runtime settings, are not stored in Interview records, and settings APIs redact token values. `.env` at project root is intentionally ignored by the runtime. | Use a managed secret store and rotation policy in hosted deployment. |
| User data isolation | Ready with deployment precondition | InterviewStore resolves `PathService` lazily per authenticated request. The interview router uses the global auth dependency; WebSocket authenticates before accept. Candidate IDs are sanitized inside the user's workspace. | Keep `AUTH_ENABLED=true` for any shared deployment and add a two-user integration test to CI. |
| Session recovery | Ready | Every workflow transition is atomically persisted, `GET /sessions/{id}` is source of truth, stream replay/resume exists, duplicate submissions are idempotent, and failures retain stage/code/message. | Add an explicit retry-from-failed-session UX; do not automatically replay an ambiguous model side effect. |

## Data and privacy notes

- Resume source text, parsed resume/JD, interview sessions, evaluations, learning events, competency states, and competency-change snapshots live under the authenticated user's workspace.
- Long-term memory writes are policy-gated (`SAVE`, `MERGE`, `UPDATE`, `IGNORE`); greetings, raw chat, weak evidence, and unresolved contradictions are ignored.
- The UI and API expose no synthetic readiness score. Dashboard actions cite persisted competency evidence or an explicit lack of evidence.
- Retention and deletion policy is not yet a product surface. A hosted launch needs candidate-visible export/delete controls and documented retention periods.

## Failure and recovery model

1. The answer is accepted only in `WAITING_ANSWER` and stored with an idempotency key.
2. Evaluation and learning updates are separate persisted records.
3. A model timeout, invalid structured response, memory failure, or unexpected exception marks the session `FAILED` with the exact failed stage.
4. A completed session cannot duplicate learning events or memory writes on replay.

The remaining recovery gap is a supported transition out of `FAILED`. For MVP, the safe behavior is to preserve the failed session and start a new one; an operator or future UX can copy the last unanswered question without mutating historical evidence.

## Go-live checklist

- [x] Auth dependency on Interview REST routes and pre-accept WebSocket auth
- [x] Per-user InterviewStore resolution
- [x] Bounded upload and extracted text
- [x] Structured output validation and model timeout
- [x] Idempotent answer submission and persisted failure state
- [x] Offline baseline plus regression comparison
- [ ] Per-user API/concurrency rate limit
- [ ] Production trace/metric exporter and alert rules
- [ ] Hosted retention/export/delete policy
- [ ] Malware scanning and file signature verification

Public launch is **no-go** until the unchecked rate-limit item is complete. The remaining unchecked items may be accepted only as explicit, time-bound beta risks.
