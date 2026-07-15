# InterviewPilot Frontend Architecture

## Boundaries

```text
Next App Router pages
        │
        ├── product-surface.ts ── mode/features/nav/route policy
        │
        ├── interview-api.ts ──── typed REST + unified stream adapter
        │          │
        │          ├── apiFetch / same-origin proxy / auth
        │          └── UnifiedWSClient / heartbeat / reconnect / replay
        │
        └── InterviewSession from backend is workflow source of truth
```

No InterviewPilot page calls `fetch` directly. All candidate material, session, history, result and competency operations go through `web/lib/interview-api.ts`, which reuses the existing `apiFetch` and proxy infrastructure.

## Product configuration

`web/lib/product-surface.ts` owns:

- `ProductMode`: `deeptutor | interviewpilot`
- typed `ProductFeatures`
- both navigation catalogs
- InterviewPilot route allow-list
- restricted Settings routes
- product name

`ProductRouteGate` is mounted in both `(workspace)` and `(utility)` layouts. DeepTutor mode returns `true` for legacy routes. InterviewPilot mode checks the central allow-list and redirects hidden product surfaces to Dashboard.

## Candidate Context

The material screen uses these backend records:

```text
uploaded source -> ResumeProfile ┐
                                ├-> CandidateProfile -> MockInterviewCapability
pasted JD ------> JobDescription┘
                    │
                    └-> JobMatchResult (evidence, gaps, priority topics)
```

Resume upload uses the existing document extractor for PDF/DOCX/text and an LLM schema extractor. Pydantic validates the result. Corrections use typed PUT endpoints, increment versions, persist JSON records, and synchronize the workflow-facing CandidateProfile. JD extraction and corrections follow the same pattern. The browser holds only editable drafts; saved context is file-backed in the active user workspace.

## Interview state and streaming

The Interview Room never infers a workflow transition. It renders the persisted `InterviewSession.stage`:

- `CREATED`
- `INTRODUCTION`
- `ASKING`
- `WAITING_ANSWER`
- `EVALUATING`
- `FOLLOW_UP_DECISION`
- `SUMMARY`
- `UPDATE_COMPETENCY`
- `COMPLETED`
- `FAILED`

The UI maps these exact states to display copy. During model work it polls the persisted session so intermediate backend transitions are visible. A turn is executed through the existing unified WebSocket with `capability=mock_interview`; heartbeat, reconnect, turn replay, progress events, model errors and timeout are inherited from `UnifiedWSClient`.

REST remains the recovery boundary:

- Refresh loads `GET /sessions/{id}`.
- A stale tab verifies stage and current question ID before submitting.
- Each answer has a stable client submission ID; retry reuses it and backend idempotency prevents duplicate evaluation.
- On stream disconnect the UI refetches the persisted session before offering retry.
- A completed session routes to the result endpoint; an incomplete result returns a conflict instead of exposing partial evaluation.

## Result security rule

The Room never renders answer evaluation, rubric, missing points or a standard answer. The result page calls `GET /sessions/{id}/result`, which succeeds only for `COMPLETED`. It shows each dimension with evidence and explanation, then strengths, weaknesses, missing points and review topics. No frontend total or radar score replaces the dimension evidence.

## UX states

Shared Interview components provide loading, empty, error and retry states. Core pages additionally handle:

- material parse progress and parse failure
- saving corrected extraction
- missing Candidate Context
- disabled System Design entry
- duplicate answer submission prevention
- evaluation/model pending states
- stream disconnect and timeout
- stale session recovery
- failed and completed sessions
- empty interview history and competency evidence

## API dependencies

| Method | Endpoint | Consumer |
| --- | --- | --- |
| GET | `/api/v1/interview/candidates/{id}/context` | Dashboard, materials, setup |
| POST/PUT | `/api/v1/interview/candidates/{id}/resume` | Resume parse and correction |
| POST/PUT | `/api/v1/interview/candidates/{id}/job-description` | JD parse and correction |
| POST | `/api/v1/interview/sessions` | Setup |
| GET | `/api/v1/interview/sessions` | Dashboard, history |
| GET | `/api/v1/interview/sessions/{id}` | Room recovery/polling |
| GET | `/api/v1/interview/sessions/{id}/result` | Completed result |
| GET | `/api/v1/interview/candidates/{id}/competencies` | Learning Progress |
| WS | `/api/v1/ws` with `mock_interview` | Start and answer workflow turns |

The existing REST start/answer endpoints remain supported for non-browser clients and contract tests.
