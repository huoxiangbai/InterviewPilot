import { apiFetch, apiUrl } from "@/lib/api";
import { UnifiedWSClient, type StreamEvent } from "@/lib/unified-ws";

export const CURRENT_CANDIDATE_ID = "current-candidate";

export type InterviewStage =
  | "CREATED"
  | "INTRODUCTION"
  | "ASKING"
  | "WAITING_ANSWER"
  | "EVALUATING"
  | "FOLLOW_UP_DECISION"
  | "SUMMARY"
  | "UPDATE_COMPETENCY"
  | "COMPLETED"
  | "FAILED";

export interface ProjectExperience {
  name: string;
  role: string;
  summary: string;
  technologies: string[];
  responsibilities: string[];
  decisions: string[];
  challenges: string[];
  outcomes: string[];
  metrics: string[];
}

export interface ResumeProfile {
  candidate_id: string;
  name: string;
  headline: string;
  summary: string;
  years_of_experience: number;
  experience_level: string;
  technology_stack: string[];
  roles: string[];
  companies: string[];
  education: string[];
  projects: ProjectExperience[];
  achievements: string[];
  source_document_ref: string;
  source_hash: string;
  version: number;
}

export interface JobDescriptionProfile {
  candidate_id: string;
  role: string;
  company: string;
  responsibilities: string[];
  must_have_skills: string[];
  preferred_skills: string[];
  experience_requirements: string[];
  domain_requirements: string[];
  source_document_ref: string;
  source_hash: string;
  version: number;
}

export interface CandidateProfile {
  candidate_id: string;
  target_role: string;
  experience_level: string;
  years_of_experience: number;
  technology_stack: string[];
  target_companies: string[];
  resume_summary: string;
  project_experience: ProjectExperience[];
  target_job_description_ref: string;
  version: number;
}

export interface MatchFinding {
  requirement: string;
  evidence: string[];
  explanation: string;
}

export interface JobMatchResult {
  strong_matches: MatchFinding[];
  partial_matches: MatchFinding[];
  missing_skills: MatchFinding[];
  interview_risks: string[];
  priority_topics: string[];
}

export interface CandidateContext {
  profile: CandidateProfile | null;
  resume: ResumeProfile | null;
  job_description: JobDescriptionProfile | null;
  job_match: JobMatchResult | null;
}

export interface InterviewQuestion {
  id: string;
  topic: string;
  prompt: string;
  parent_question_id: string | null;
  sequence: number;
  asked_at: string;
}

export interface InterviewAnswer {
  id: string;
  question_id: string;
  submission_id: string;
  content: string;
  answered_at: string;
}

export interface InterviewSession {
  id: string;
  candidate_id: string;
  conversation_session_id: string;
  session_type: string;
  target_role: string;
  difficulty: string;
  topics: string[];
  stage: InterviewStage;
  questions: InterviewQuestion[];
  answers: InterviewAnswer[];
  evaluation_ids: string[];
  competency_change_ids: string[];
  summary: string;
  question_count: number;
  follow_up_count: number;
  max_questions: number;
  max_follow_ups: number;
  failure_code: string;
  failure_message: string;
  failure_stage: string;
  started_at: string | null;
  completed_at: string | null;
  updated_at: string;
}

export interface EvaluationDimension {
  score: number;
  evidence: string[];
  explanation: string;
}

export interface AnswerEvaluation {
  id: string;
  question_id: string;
  answer_id: string;
  topic: string;
  correctness: EvaluationDimension;
  depth: EvaluationDimension;
  clarity: EvaluationDimension;
  practical_experience: EvaluationDimension;
  completeness: EvaluationDimension;
  strengths: string[];
  weaknesses: string[];
  missing_points: string[];
  evidence: string[];
  follow_up_topics: string[];
  improved_answer_structure: string[];
}

export interface InterviewHistory {
  session: InterviewSession;
  evaluations: AnswerEvaluation[];
  learning_events: Array<Record<string, unknown>>;
  competency_changes: CompetencyChange[];
}

export interface CompetencyChange {
  id: string;
  topic: string;
  category: string;
  mastery_before: number;
  mastery_after: number;
  confidence_before: number;
  confidence_after: number;
  evidence_count_before: number;
  evidence_count_after: number;
  reason: string;
  changed_at: string;
}

export interface InterviewTurnResponse {
  result: {
    response?: string;
    workflow_stage?: InterviewStage;
    interview_session_id?: string;
    idempotent_replay?: boolean;
    answer_evaluation?: AnswerEvaluation;
  };
  events: Array<Record<string, unknown>>;
}

export interface CompetencyState {
  id: string;
  candidate_id: string;
  topic: string;
  category: string;
  mastery_score: number;
  confidence: number;
  evidence_count: number;
  strengths: string[];
  weaknesses: string[];
  error_patterns: string[];
  last_practiced_at: string | null;
  next_review_at: string | null;
  last_update_reason: string;
}

export interface RecommendedAction {
  title: string;
  reason: string;
  topic: string;
  source: "competency_state" | "job_match" | "insufficient_evidence";
}

export interface InterviewDashboard {
  candidate_goal: {
    target_role: string;
    target_company: string;
    experience_level: string;
  };
  current_focus: {
    weak_topics: string[];
    recommended_actions: RecommendedAction[];
  };
  interview_activity: {
    recent_sessions: InterviewSession[];
    completed_interviews: number;
  };
  competency_overview: {
    top_strengths: CompetencyState[];
    main_weaknesses: CompetencyState[];
  };
  next_action: RecommendedAction;
}

export class InterviewApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await apiFetch(apiUrl(`/api/v1/interview${path}`), init);
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) message = payload.detail;
    } catch {}
    throw new InterviewApiError(message, response.status);
  }
  return (await response.json()) as T;
}

const jsonHeaders = { "Content-Type": "application/json" };

export function getCandidateContext(
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<CandidateContext> {
  return requestJson(`/candidates/${encodeURIComponent(candidateId)}/context`);
}

export function uploadResume(
  file: File,
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<ResumeProfile> {
  const form = new FormData();
  form.append("file", file);
  return requestJson(`/candidates/${encodeURIComponent(candidateId)}/resume`, {
    method: "POST",
    body: form,
  });
}

export function saveResume(
  resume: ResumeProfile,
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<ResumeProfile> {
  const {
    candidate_id: _candidateId,
    source_document_ref: _sourceRef,
    source_hash: _sourceHash,
    version: _version,
    ...editable
  } = resume;
  void _candidateId;
  void _sourceRef;
  void _sourceHash;
  void _version;
  return requestJson(`/candidates/${encodeURIComponent(candidateId)}/resume`, {
    method: "PUT",
    headers: jsonHeaders,
    body: JSON.stringify(editable),
  });
}

export function parseJobDescription(
  text: string,
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<JobDescriptionProfile> {
  return requestJson(`/candidates/${encodeURIComponent(candidateId)}/job-description`, {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ text, filename: "target-job.txt" }),
  });
}

export function saveJobDescription(
  job: JobDescriptionProfile,
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<JobDescriptionProfile> {
  const {
    candidate_id: _candidateId,
    source_document_ref: _sourceRef,
    source_hash: _sourceHash,
    version: _version,
    ...editable
  } = job;
  void _candidateId;
  void _sourceRef;
  void _sourceHash;
  void _version;
  return requestJson(
    `/candidates/${encodeURIComponent(candidateId)}/job-description`,
    {
      method: "PUT",
      headers: jsonHeaders,
      body: JSON.stringify(editable),
    },
  );
}

export interface CreateInterviewInput {
  session_type: "mock_technical" | "project_interview" | "system_design";
  target_role: string;
  difficulty: "easy" | "medium" | "hard";
  topics: string[];
  max_questions: number;
  max_follow_ups?: number;
}

export function createInterview(
  input: CreateInterviewInput,
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<InterviewSession> {
  return requestJson("/sessions", {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ candidate_id: candidateId, ...input }),
  });
}

export function startInterview(sessionId: string): Promise<InterviewTurnResponse> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/start`, {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ model_timeout_seconds: 90 }),
  });
}

export function submitInterviewAnswer(
  sessionId: string,
  answer: string,
  submissionId: string,
): Promise<InterviewTurnResponse> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/answers`, {
    method: "POST",
    headers: jsonHeaders,
    body: JSON.stringify({ answer, submission_id: submissionId, model_timeout_seconds: 90 }),
  });
}

/**
 * Run one interview workflow turn over DeepTutor's replayable unified stream.
 * The persisted InterviewSession remains the source of truth; stream events
 * are transport/progress signals and recovery always falls back to GET state.
 */
export function streamInterviewTurn(
  session: InterviewSession,
  content: string,
  submissionId?: string,
  onEvent?: (event: StreamEvent) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    let settled = false;
    let connectTimer: ReturnType<typeof setInterval> | null = null;
    const timeout = setTimeout(() => finish(new Error("Interview model timed out.")), 100_000);
    const client = new UnifiedWSClient(
      (event) => {
        onEvent?.(event);
        if (event.type === "result") finish();
        if (event.type === "error") finish(new Error(event.content || "Interview stream failed."));
      },
      () => finish(new Error("Interview stream disconnected after retry attempts.")),
    );

    function finish(error?: Error) {
      if (settled) return;
      settled = true;
      clearTimeout(timeout);
      if (connectTimer) clearInterval(connectTimer);
      client.disconnect();
      if (error) reject(error);
      else resolve();
    }

    client.connect();
    const startedAt = Date.now();
    connectTimer = setInterval(() => {
      if (client.connected) {
        if (connectTimer) clearInterval(connectTimer);
        connectTimer = null;
        client.send({
          type: "start_turn",
          content,
          capability: "mock_interview",
          session_id: session.conversation_session_id,
          config: {
            candidate_id: session.candidate_id,
            interview_session_id: session.id,
            answer_submission_id: submissionId ?? "",
            model_timeout_seconds: 90,
            session_type: session.session_type,
            target_role: session.target_role,
            difficulty: session.difficulty,
            topics: session.topics,
            max_questions: session.max_questions,
            max_follow_ups: session.max_follow_ups,
          },
        });
      } else if (Date.now() - startedAt > 10_000) {
        finish(new Error("Could not connect to the interview stream."));
      }
    }, 50);
  });
}

export function getInterview(sessionId: string): Promise<InterviewSession> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}`);
}

export function getInterviewResult(sessionId: string): Promise<InterviewHistory> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/result`);
}

export function getInterviewHistory(sessionId: string): Promise<InterviewHistory> {
  return requestJson(`/sessions/${encodeURIComponent(sessionId)}/history`);
}

export function listInterviews(
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<InterviewSession[]> {
  return requestJson<{ sessions: InterviewSession[] }>(
    `/sessions?candidate_id=${encodeURIComponent(candidateId)}`,
  ).then((payload) => payload.sessions);
}

export function listCompetencies(
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<CompetencyState[]> {
  return requestJson<{ competencies: CompetencyState[] }>(
    `/candidates/${encodeURIComponent(candidateId)}/competencies`,
  ).then((payload) => payload.competencies);
}

export function getInterviewDashboard(
  candidateId = CURRENT_CANDIDATE_ID,
): Promise<InterviewDashboard> {
  return requestJson(`/candidates/${encodeURIComponent(candidateId)}/dashboard`);
}
