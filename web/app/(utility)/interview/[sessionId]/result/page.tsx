"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, BookOpenCheck, CheckCircle2 } from "lucide-react";

import {
  ErrorState,
  InterviewPage,
  LoadingState,
  cardClass,
} from "@/components/interview/InterviewPage";
import { getInterviewResult, type AnswerEvaluation, type InterviewHistory } from "@/lib/interview-api";
import { useParams } from "next/navigation";

const dimensionKeys = ["correctness", "depth", "clarity", "practical_experience", "completeness"] as const;

export default function InterviewResultPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const [history, setHistory] = useState<InterviewHistory | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setHistory(await getInterviewResult(sessionId));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load the interview result.");
    } finally {
      setLoading(false);
    }
  }, [sessionId]);

  useEffect(() => void load(), [load]);

  const aggregate = useMemo(() => history ? aggregateEvaluations(history.evaluations) : null, [history]);
  if (loading) return <LoadingState label="Loading evidence-based result…" />;
  if (!history || !aggregate) return <ErrorState message={error || "Result is not available yet."} onRetry={() => void load()} />;

  const strengths = unique(history.evaluations.flatMap((evaluation) => evaluation.strengths));
  const weaknesses = unique(history.evaluations.flatMap((evaluation) => evaluation.weaknesses));
  const missing = unique(history.evaluations.flatMap((evaluation) => evaluation.missing_points));
  const review = unique(history.evaluations.flatMap((evaluation) => evaluation.follow_up_topics).concat(missing));

  return (
    <InterviewPage
      title="Interview Result"
      description={`${history.session.target_role || "Mock interview"} · ${history.session.question_count} questions · ${history.session.difficulty}`}
      actions={<Link href="/interview/history" className="inline-flex items-center gap-2 rounded-lg border border-[var(--border)] px-3 py-2 text-sm"><ArrowLeft size={14} /> History</Link>}
    >
      <section className={`${cardClass} mb-6`}>
        <div className="flex items-start gap-3"><CheckCircle2 className="mt-0.5 text-emerald-500" size={22} /><div><h2 className="font-semibold">Session summary</h2><p className="mt-2 text-sm leading-6 text-[var(--muted-foreground)]">{history.session.summary || "The interview completed successfully."}</p></div></div>
      </section>

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        {dimensionKeys.map((key) => {
          const item = aggregate[key];
          return <div key={key} className={cardClass}><div className="text-xs font-medium capitalize text-[var(--muted-foreground)]">{key.replaceAll("_", " ")}</div><div className="mt-2 text-2xl font-semibold">{Math.round(item.score * 100)}<span className="text-sm text-[var(--muted-foreground)]">/100</span></div><p className="mt-3 text-xs leading-5 text-[var(--muted-foreground)]">{item.explanations[0] || "No explanation provided."}</p></div>;
        })}
      </section>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <EvidenceList title="Strengths" items={strengths} empty="No durable strength was identified yet." tone="good" />
        <EvidenceList title="Weaknesses" items={weaknesses} empty="No specific weakness was recorded." tone="warn" />
        <EvidenceList title="Missing points" items={missing} empty="No missing point was recorded." tone="warn" />
        <EvidenceList title="Recommended review topics" items={review} empty="Complete more interviews to build a review plan." tone="plain" icon={<BookOpenCheck size={18} />} />
      </div>

      <section className={`${cardClass} mt-6`}>
        <h2 className="text-lg font-semibold">Interview transcript</h2>
        <p className="mt-1 text-sm text-[var(--muted-foreground)]">Persisted questions, follow-ups, and submitted answers in their original order.</p>
        <div className="mt-5 space-y-4">{history.session.questions.map((question) => {
          const answer = history.session.answers.find((item) => item.question_id === question.id);
          const evaluation = history.evaluations.find((item) => item.question_id === question.id);
          return <article key={question.id} className="rounded-xl border border-[var(--border)] p-4"><div className="flex flex-wrap items-center gap-2"><span className="text-xs font-semibold text-[var(--muted-foreground)]">Question {question.sequence}</span>{question.parent_question_id && <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10px] font-semibold">Follow-up</span>}<span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10px]">{question.topic}</span></div><p className="mt-2 text-sm font-medium leading-6">{question.prompt}</p><div className="mt-3 rounded-lg bg-[var(--muted)]/40 p-3"><div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--muted-foreground)]">Your answer</div><p className="mt-1.5 whitespace-pre-wrap text-sm leading-6">{answer?.content || "No answer was persisted."}</p></div>{evaluation && <div className="mt-3 text-xs leading-5 text-[var(--muted-foreground)]"><span className="font-semibold text-[var(--foreground)]">Evaluation:</span> {evaluation.correctness.explanation}</div>}</article>;
        })}</div>
      </section>

      <section className={`${cardClass} mt-6`}>
        <h2 className="text-lg font-semibold">Resulting competency changes</h2>
        <p className="mt-1 text-sm text-[var(--muted-foreground)]">Immutable snapshots recorded when each evaluated answer updated the learning state.</p>
        {history.competency_changes.length ? <div className="mt-4 space-y-3">{history.competency_changes.map((change) => {
          const delta = change.mastery_after - change.mastery_before;
          return <div key={change.id} className="rounded-xl border border-[var(--border)] p-4"><div className="flex flex-wrap items-center justify-between gap-2"><div><span className="text-xs uppercase tracking-wider text-[var(--muted-foreground)]">{change.category}</span><h3 className="font-semibold">{change.topic}</h3></div><div className="text-right"><div className={`font-semibold ${delta >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-amber-700 dark:text-amber-300"}`}>{Math.round(change.mastery_before * 100)}% → {Math.round(change.mastery_after * 100)}% ({delta >= 0 ? "+" : ""}{Math.round(delta * 100)} pts)</div><div className="text-[10px] text-[var(--muted-foreground)]">evidence {change.evidence_count_before} → {change.evidence_count_after}</div></div></div><p className="mt-2 text-xs leading-5 text-[var(--muted-foreground)]">{change.reason}</p></div>;
        })}</div> : <p className="mt-3 text-sm text-[var(--muted-foreground)]">This session predates competency-change snapshots. Its learning events remain available above.</p>}
      </section>

      <section className={`${cardClass} mt-6`}>
        <h2 className="text-lg font-semibold">Evidence and explanations</h2>
        <p className="mt-1 text-sm text-[var(--muted-foreground)]">Every score below is tied to the evaluator&apos;s evidence, not just a visual total.</p>
        <div className="mt-5 space-y-5">
          {history.evaluations.map((evaluation, index) => (
            <article key={evaluation.id} className="rounded-xl border border-[var(--border)] p-4">
              <h3 className="font-semibold">Answer {index + 1}: {evaluation.topic}</h3>
              <div className="mt-4 grid gap-4 md:grid-cols-2">
                {dimensionKeys.map((key) => {
                  const dimension = evaluation[key];
                  return <div key={key} className="rounded-lg bg-[var(--muted)]/40 p-3"><div className="flex justify-between text-xs font-semibold capitalize"><span>{key.replaceAll("_", " ")}</span><span>{Math.round(dimension.score * 100)}/100</span></div><p className="mt-2 text-xs leading-5 text-[var(--muted-foreground)]">{dimension.explanation}</p>{dimension.evidence.length > 0 && <ul className="mt-2 space-y-1 text-xs">{dimension.evidence.map((item) => <li key={item}>“{item}”</li>)}</ul>}</div>;
                })}
              </div>
            </article>
          ))}
        </div>
      </section>
    </InterviewPage>
  );
}

function aggregateEvaluations(evaluations: AnswerEvaluation[]) {
  return Object.fromEntries(dimensionKeys.map((key) => {
    const dimensions = evaluations.map((evaluation) => evaluation[key]);
    const score = dimensions.length ? dimensions.reduce((total, item) => total + item.score, 0) / dimensions.length : 0;
    return [key, { score, explanations: dimensions.map((item) => item.explanation), evidence: dimensions.flatMap((item) => item.evidence) }];
  })) as Record<(typeof dimensionKeys)[number], { score: number; explanations: string[]; evidence: string[] }>;
}

function unique(items: string[]) { return [...new Set(items.filter(Boolean))]; }

function EvidenceList({ title, items, empty, tone, icon }: { title: string; items: string[]; empty: string; tone: "good" | "warn" | "plain"; icon?: React.ReactNode }) {
  const toneClass = tone === "good" ? "text-emerald-600 dark:text-emerald-400" : tone === "warn" ? "text-amber-700 dark:text-amber-300" : "text-[var(--foreground)]";
  return <section className={cardClass}><h2 className={`flex items-center gap-2 font-semibold ${toneClass}`}>{icon}{title}</h2>{items.length ? <ul className="mt-3 space-y-2 text-sm leading-6">{items.map((item) => <li key={item} className="flex gap-2"><span aria-hidden>•</span><span>{item}</span></li>)}</ul> : <p className="mt-3 text-sm text-[var(--muted-foreground)]">{empty}</p>}</section>;
}
