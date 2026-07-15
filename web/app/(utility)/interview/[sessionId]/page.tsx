"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { AlertTriangle, ArrowRight, Loader2, Send } from "lucide-react";

import { ErrorState, LoadingState } from "@/components/interview/InterviewPage";
import Button from "@/components/ui/Button";
import {
  getInterview,
  streamInterviewTurn,
  type InterviewSession,
} from "@/lib/interview-api";

const ACTIVE_STAGES = new Set(["INTRODUCTION", "ASKING", "EVALUATING", "FOLLOW_UP_DECISION", "SUMMARY", "UPDATE_COMPETENCY"]);

export default function InterviewRoomPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const router = useRouter();
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [answer, setAnswer] = useState("");
  const [loading, setLoading] = useState(true);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [disconnected, setDisconnected] = useState(false);
  const submissionRef = useRef<{ id: string; answer: string } | null>(null);

  const recover = useCallback(async () => {
    setError("");
    try {
      const current = await getInterview(sessionId);
      setSession(current);
      setDisconnected(false);
      return current;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not recover this interview.");
      throw cause;
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => {
    let cancelled = false;
    void getInterview(sessionId)
      .then(async (current) => {
        if (cancelled) return;
        setSession(current);
        setLoading(false);
        if (current.stage === "CREATED") {
          setPending(true);
          try {
            await streamInterviewTurn(current, "Start the interview.");
            if (!cancelled) await recover();
          } catch (cause) {
            if (!cancelled) {
              setDisconnected(true);
              setError(cause instanceof Error ? cause.message : "The interviewer did not respond.");
              await recover().catch(() => undefined);
            }
          } finally {
            if (!cancelled) setPending(false);
          }
        }
      })
      .catch((cause) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : "Interview not found.");
          setLoading(false);
        }
      });
    return () => { cancelled = true; };
  }, [recover, sessionId]);

  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => {
      getInterview(sessionId).then(setSession).catch(() => setDisconnected(true));
    }, 1200);
    return () => window.clearInterval(timer);
  }, [pending, sessionId]);

  const currentQuestion = session?.questions.at(-1) ?? null;
  const isFollowUp = Boolean(currentQuestion?.parent_question_id);
  const canAnswer = session?.stage === "WAITING_ANSWER" && !pending;
  const progress = session ? Math.min(100, Math.round((session.question_count / session.max_questions) * 100)) : 0;

  const statusCopy = useMemo(() => {
    if (!session) return "Recovering session";
    const labels: Record<string, string> = {
      CREATED: "Ready to start",
      INTRODUCTION: "Interviewer is introducing the session",
      ASKING: "Generating the next question",
      WAITING_ANSWER: "Waiting for your answer",
      EVALUATING: "Evaluating your submitted answer",
      FOLLOW_UP_DECISION: "Deciding whether to follow up",
      SUMMARY: "Preparing your interview summary",
      UPDATE_COMPETENCY: "Updating learning progress",
      COMPLETED: "Interview completed",
      FAILED: "Interview interrupted",
    };
    return labels[session.stage] ?? session.stage;
  }, [session]);

  const submit = async (retry = false) => {
    if (!session || !currentQuestion) return;
    const payload = retry
      ? submissionRef.current
      : { id: globalThis.crypto?.randomUUID?.() ?? `${Date.now()}-${Math.random()}`, answer: answer.trim() };
    if (!payload?.answer || pending) return;
    setPending(true);
    setError("");
    setDisconnected(false);
    submissionRef.current = payload;
    try {
      const latest = await getInterview(sessionId);
      const latestQuestion = latest.questions.at(-1);
      if (latest.stage !== "WAITING_ANSWER" || latestQuestion?.id !== currentQuestion.id) {
        setSession(latest);
        setAnswer("");
        setError("The interview advanced in another tab. The latest state has been restored.");
        return;
      }
      await streamInterviewTurn(latest, payload.answer, payload.id);
      const updated = await getInterview(sessionId);
      setSession(updated);
      setAnswer("");
      submissionRef.current = null;
      if (updated.stage === "COMPLETED") router.replace(`/interview/${sessionId}/result`);
    } catch (cause) {
      setDisconnected(true);
      setError(cause instanceof Error ? cause.message : "Connection lost while submitting your answer.");
      await recover().catch(() => undefined);
    } finally {
      setPending(false);
    }
  };

  if (loading) return <LoadingState label="Recovering interview session…" />;
  if (!session) return <ErrorState message={error || "Interview not found."} onRetry={() => void recover()} />;

  return (
    <div className="flex h-full min-h-0 flex-col bg-[var(--background)]">
      <header className="border-b border-[var(--border)] bg-[var(--card)] px-6 py-4">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-xs font-medium uppercase tracking-wider text-[var(--muted-foreground)]">{session.session_type.replaceAll("_", " ")} · {session.difficulty}</div>
            <h1 className="mt-1 text-lg font-semibold">{session.target_role || "Mock Interview"}</h1>
          </div>
          <div className="min-w-64">
            <div className="flex justify-between text-xs text-[var(--muted-foreground)]"><span>{statusCopy}</span><span>{session.question_count}/{session.max_questions}</span></div>
            <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[var(--muted)]"><div className="h-full rounded-full bg-[var(--primary)] transition-all" style={{ width: `${progress}%` }} /></div>
          </div>
        </div>
      </header>

      <main className="min-h-0 flex-1 overflow-y-auto px-6 py-8">
        <div className="mx-auto grid max-w-6xl gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
          <section className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-6 lg:p-8">
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]">
              {isFollowUp ? "Follow-up" : `Question ${currentQuestion?.sequence ?? session.question_count}`}
              {currentQuestion?.topic && <span className="rounded-full bg-[var(--muted)] px-2 py-1 normal-case tracking-normal">{currentQuestion.topic}</span>}
            </div>
            {currentQuestion ? (
              <p className="mt-5 text-xl leading-8 text-[var(--foreground)]">{currentQuestion.prompt}</p>
            ) : (
              <div className="mt-8 flex items-center gap-2 text-sm text-[var(--muted-foreground)]"><Loader2 className="h-4 w-4 animate-spin" /> The interviewer is preparing the first question.</div>
            )}

            {session.stage !== "COMPLETED" && session.stage !== "FAILED" && (
              <div className="mt-8 border-t border-[var(--border)] pt-6">
                <label className="text-sm font-semibold" htmlFor="interview-answer">Your answer</label>
                <textarea
                  id="interview-answer"
                  className="mt-3 min-h-44 w-full resize-y rounded-xl border border-[var(--border)] bg-[var(--background)] p-4 text-sm leading-6 outline-none focus:border-[var(--foreground)]/40 disabled:opacity-60"
                  value={answer}
                  disabled={!canAnswer}
                  onChange={(event) => setAnswer(event.target.value)}
                  placeholder={canAnswer ? "Answer in your own words. Evaluation is hidden until you submit." : statusCopy}
                />
                <div className="mt-3 flex items-center justify-between gap-4">
                  <p className="text-xs text-[var(--muted-foreground)]">Your answer is submitted once. The workflow decides follow-up, next question, or completion.</p>
                  <Button loading={pending} disabled={!canAnswer || !answer.trim()} icon={<Send size={15} />} onClick={() => void submit()}>Submit answer</Button>
                </div>
              </div>
            )}

            {session.stage === "COMPLETED" && (
              <div className="mt-8 rounded-xl bg-emerald-500/10 p-5"><h2 className="font-semibold">Interview complete</h2><p className="mt-2 text-sm text-[var(--muted-foreground)]">Your evidence-based result is ready.</p><Link className="mt-4 inline-flex items-center gap-2 text-sm font-semibold" href={`/interview/${sessionId}/result`}>View interview result <ArrowRight size={14} /></Link></div>
            )}
          </section>

          <aside className="space-y-4">
            <div className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5"><h2 className="text-sm font-semibold">Workflow state</h2><div className="mt-3 inline-flex rounded-full bg-[var(--muted)] px-3 py-1 text-xs font-semibold">{session.stage}</div><p className="mt-3 text-xs leading-5 text-[var(--muted-foreground)]">This state comes directly from the persisted interview session.</p></div>
            {pending && ACTIVE_STAGES.has(session.stage) && <div className="rounded-2xl border border-blue-500/20 bg-blue-500/5 p-5 text-sm"><div className="flex items-center gap-2 font-semibold"><Loader2 className="h-4 w-4 animate-spin" /> Model work in progress</div><p className="mt-2 text-xs leading-5 text-[var(--muted-foreground)]">Keep this page open. If the connection drops, the session can be restored from its ID.</p></div>}
            {(error || disconnected || session.stage === "FAILED") && <div className="rounded-2xl border border-amber-500/20 bg-amber-500/5 p-5 text-sm"><div className="flex items-center gap-2 font-semibold"><AlertTriangle size={16} /> Session interrupted</div><p className="mt-2 text-xs leading-5 text-[var(--muted-foreground)]">{session.failure_message || error || "The latest persisted state will be recovered."}</p><div className="mt-4 flex flex-wrap gap-2"><Button size="sm" variant="secondary" onClick={() => void recover()}>Recover state</Button>{submissionRef.current && session.stage !== "FAILED" && <Button size="sm" onClick={() => void submit(true)}>Retry submission</Button>}<Link href="/interview/new" className="rounded-lg px-3 py-1.5 text-xs font-medium">New interview</Link></div></div>}
          </aside>
        </div>
      </main>
    </div>
  );
}
