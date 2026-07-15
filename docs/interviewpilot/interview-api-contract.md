# InterviewPilot API and Event Contract

## General contract

- Base path: `/api/v1/interview`
- Authentication and workspace isolation: reuse the existing DeepTutor API auth dependency and active PathService scope.
- Content type: `application/json`.
- Datetimes: timezone-aware ISO 8601 UTC strings.
- Interview execution: REST start/submit internally invokes the existing `ChatOrchestrator` with `active_capability="mock_interview"`.
- Streaming: WebSocket clients may invoke the same Capability through the existing unified WebSocket. No second event transport is introduced.
- Unknown fields are rejected by request schemas.

## Candidate

### Read candidate

`GET /candidates/{candidate_id}`

Returns the persisted `CandidateProfile`. Returns `404` when absent.

### Create or update candidate

`PUT /candidates/{candidate_id}`

Body fields are optional so the operation can create a partial profile or patch an existing one:

```json
{
  "target_role": "Java Backend Engineer",
  "experience_level": "senior",
  "years_of_experience": 6,
  "technology_stack": ["Java", "Redis", "Kafka"],
  "target_companies": ["Example Corp"],
  "target_job_description_ref": "jd:current",
  "resume_summary": "Backend engineer focused on distributed systems.",
  "project_experience": [],
  "interview_goals": ["Improve system design depth"],
  "communication_preferences": {"language": "zh", "feedback": "direct"},
  "long_term_career_goals": ["Staff engineer"]
}
```

The server owns `candidate_id`, timestamps and version. Existing records increment version.

## Interview Session

### Create

`POST /sessions` -> `201`

```json
{
  "candidate_id": "candidate-1",
  "conversation_session_id": "optional-existing-chat-session",
  "session_type": "mock_technical",
  "target_role": "Java Backend Engineer",
  "difficulty": "medium",
  "topics": ["JVM GC", "Java concurrency"],
  "max_questions": 5,
  "max_follow_ups": 2,
  "timeout_seconds": 1800
}
```

Returns an `InterviewSession` in `CREATED`. If target_role is omitted, the CandidateProfile value is used. Creating the business InterviewSession does not create or copy chat messages.

### Start

`POST /sessions/{session_id}/start`

```json
{"model_timeout_seconds": 90}
```

Valid from `CREATED`. It generates and persists exactly one question and returns `WAITING_ANSWER`. A completed session returns its completed result idempotently. Other states return `409`.

### Submit answer

`POST /sessions/{session_id}/answers`

```json
{
  "submission_id": "client-generated-stable-id",
  "answer": "Minor GC normally collects the young generation...",
  "model_timeout_seconds": 90
}
```

`submission_id` is required. Retrying the same ID is idempotent and returns `idempotent_replay=true`; it never evaluates the next question or repeats Learning/Memory writes. A new ID is accepted only in `WAITING_ANSWER`.

The response envelope is:

```json
{
  "result": {
    "response": "next question or final summary",
    "interview_session_id": "...",
    "workflow_stage": "WAITING_ANSWER",
    "question_count": 1,
    "follow_up_count": 1,
    "answer_evaluation": {},
    "competency_state": {}
  },
  "events": []
}
```

### Current state

`GET /sessions/{session_id}`

Returns the persisted InterviewSession, including question/answer chain, state, limits, failure diagnostics and completion markers.

### History

`GET /sessions/{session_id}/history`

```json
{
  "session": {},
  "evaluations": [],
  "learning_events": []
}
```

Records are resolved in the order of the IDs stored by the InterviewSession.

### Completed result

`GET /sessions/{session_id}/result`

Returns the same history bundle only when the Session is `COMPLETED`; otherwise returns `409` with the current state.

## Competency

### List

`GET /candidates/{candidate_id}/competencies`

Returns `{ "competencies": [...] }`, sorted by category/topic.

### Detail

`GET /candidates/{candidate_id}/competencies/{category}/{topic}`

Returns a `CompetencyState` or `404`. The topic path segment must be URL encoded. `last_update_reason` explains the most recent deterministic mastery change.

## Workflow and error states

Public states currently include:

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

Errors:

| HTTP/status | Meaning |
| --- | --- |
| 400/422 | Invalid identifier or request schema. |
| 404 | Candidate, session or competency not found. |
| 409 | Operation is invalid in the persisted workflow state. |
| 502 | Capability/model/memory execution failed; Session is persisted as FAILED. |

FAILED diagnostics:

```json
{
  "stage": "FAILED",
  "failure_code": "STRUCTURED_OUTPUT_INVALID",
  "failure_stage": "EVALUATING",
  "failure_message": "...",
  "failed_at": "..."
}
```

Known failure codes are `MODEL_TIMEOUT`, `STRUCTURED_OUTPUT_INVALID`, `INVALID_WORKFLOW_STATE`, and `CAPABILITY_FAILURE`.

## Streaming / Events

Interview events reuse `StreamBus`. They are emitted as normal `observation` events:

```json
{
  "type": "observation",
  "source": "mock_interview",
  "stage": "waiting_answer",
  "content": "interview.question.created",
  "metadata": {
    "interview_event": "interview.question.created",
    "interview_session_id": "...",
    "candidate_id": "..."
  }
}
```

Stable Interview event names:

| Event | Emitted after durable action |
| --- | --- |
| `interview.session.started` | Session start time and INTRODUCTION are persisted. |
| `interview.question.created` | Main question is persisted and state is WAITING_ANSWER. |
| `interview.answer.received` | Answer and submission ID are persisted. |
| `interview.evaluation.completed` | Structured evaluation is persisted. |
| `interview.follow_up.created` | Follow-up question and counter are persisted. |
| `competency.updated` | LearningEvent and deterministic CompetencyState are persisted. |
| `interview.session.completed` | Summary, Memory completion marker and COMPLETED are persisted. |
| `interview.session.failed` | FAILED diagnostics are persisted. |

Every successful turn ends with the existing Capability `result` event and then the orchestrator `done` event. REST responses collect these same events; WebSocket clients receive them incrementally.

## Structured payload stability

Answer evaluation requires:

```json
{
  "correctness": {"score": 0.0, "evidence": [], "explanation": ""},
  "depth": {"score": 0.0, "evidence": [], "explanation": ""},
  "clarity": {"score": 0.0, "evidence": [], "explanation": ""},
  "practical_experience": {"score": 0.0, "evidence": [], "explanation": ""},
  "completeness": {"score": 0.0, "evidence": [], "explanation": ""},
  "strengths": [],
  "weaknesses": [],
  "missing_points": [],
  "evidence": [],
  "follow_up_topics": [],
  "follow_up_questions": [],
  "improved_answer_structure": []
}
```

Fields may be added only in a backward-compatible way during Stage A. Renaming/removing fields or changing score semantics requires a versioned contract/rubric.
