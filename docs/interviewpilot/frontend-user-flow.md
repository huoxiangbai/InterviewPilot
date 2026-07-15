# InterviewPilot Frontend User Flow

## First-time preparation

```text
Dashboard
   └─ Resume & Target Job
        ├─ upload resume
        │    ├─ uploading/parsing
        │    ├─ parse error -> retry/replace
        │    └─ structured fields -> user correction -> save
        └─ paste JD
             ├─ extracting
             ├─ parse error -> retry
             └─ requirements -> user correction -> save
                       │
                       └─ persisted Candidate Context
```

The user can correct experience summary, level, years, technology stack, roles, education and project evidence. JD correction covers role, company, responsibilities, must-have skills, preferred skills and experience requirements.

## Mock interview

1. Open `/interview/new`.
2. Choose Technical Interview or Project Interview. System Design is visible but disabled and marked Coming Soon.
3. Confirm target role, difficulty, topics, question count and follow-up limit.
4. Create the persisted InterviewSession and navigate using its session ID.
5. The Room starts the backend workflow over the unified stream.
6. The user sees one current question and submits one answer only while state is `WAITING_ANSWER`.
7. After submission the Room disables the composer. The backend evaluates, updates competency, and decides follow-up, next topic or finish.
8. The UI refetches the session and renders the next backend state. It never chooses a follow-up itself.
9. On `COMPLETED`, navigate to the evidence-based result.

## Refresh and interruption

```text
refresh / reconnect
      │
      ├─ GET session by URL id
      ├─ render persisted workflow stage
      ├─ active model work -> poll current stage
      └─ disconnect -> refetch state
              ├─ backend advanced -> show latest question/result
              └─ still waiting -> retry same submission id
```

Before every submit the client reloads the session and checks both `WAITING_ANSWER` and current question ID. A stale second tab cannot answer a question that has already advanced. The submit button is disabled during a request. Network retry uses the same idempotency key.

If the persisted session is `FAILED`, the Room shows failure stage/message and offers state recovery or a new interview. It does not fabricate a next workflow state.

## Interview result

The result route is available only after backend completion. It displays:

- session summary
- correctness, depth, clarity, practical experience and completeness
- evidence and explanation for each dimension and answer
- strengths and weaknesses
- missing points
- recommended review topics

No standard answer, hidden rubric or missing point is displayed in the Room before the user submits. Partial evaluation is also not exposed through the completed-result endpoint.

## Empty and fallback routes

- Dashboard explains missing resume/JD evidence.
- History prompts the user to create the first interview.
- Learning Progress prompts the user to complete an evaluated interview.
- Interview Coach is an explicit Coming Soon surface.
- Hidden DeepTutor URLs return the user to Dashboard in InterviewPilot mode.
