"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import {
  EmptyState,
  ErrorState,
  InterviewPage,
  LoadingState,
  cardClass,
} from "@/components/interview/InterviewPage";
import { listCompetencies, type CompetencyState } from "@/lib/interview-api";

export default function LearningProgressPage() {
  const [items, setItems] = useState<CompetencyState[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [category, setCategory] = useState("all");
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setItems(await listCompetencies());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load learning progress.");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => void load(), [load]);

  const categories = useMemo(() => [...new Set(items.map((item) => item.category))], [items]);
  const visible = category === "all" ? items : items.filter((item) => item.category === category);

  return (
    <InterviewPage title="Learning Progress" description="Every strength and weakness below is derived from persisted, evaluated interview answers.">
      {!loading && items.length > 0 && <div className="mb-5 flex flex-wrap gap-2"><button onClick={() => setCategory("all")} className={pill(category === "all")}>All categories</button>{categories.map((item) => <button key={item} onClick={() => setCategory(item)} className={pill(category === item)}>{item}</button>)}</div>}
      {loading ? <LoadingState /> : error ? <ErrorState message={error} onRetry={() => void load()} /> : items.length === 0 ? <EmptyState title="No competency evidence yet" description="Complete a mock interview to create your first evidence-backed learning state." href="/interview/new" action="Start mock interview" /> : <div className="grid gap-4 lg:grid-cols-2">{visible.map((item) => <CompetencyCard key={item.id} item={item} />)}</div>}
    </InterviewPage>
  );
}

function CompetencyCard({ item }: { item: CompetencyState }) {
  const level = item.mastery_score >= 0.75 ? "Current strength" : item.mastery_score < 0.55 ? "Current weakness" : "Developing";
  const explanation = item.evidence_count < 3
    ? `The estimate is provisional because it uses only ${item.evidence_count} evaluated answer${item.evidence_count === 1 ? "" : "s"}.`
    : `The estimate combines ${item.evidence_count} evaluated answers and weights recent evidence more heavily.`;
  return <article className={cardClass}>
    <div className="flex items-start justify-between gap-3"><div><div className="text-xs uppercase tracking-wider text-[var(--muted-foreground)]">{item.category}</div><h2 className="mt-1 text-lg font-semibold">{item.topic}</h2><span className="mt-2 inline-block rounded-full bg-[var(--muted)] px-2.5 py-1 text-[10px] font-semibold">{level}</span></div><div className="text-right"><div className="text-2xl font-semibold">{Math.round(item.mastery_score * 100)}%</div><div className="text-[10px] text-[var(--muted-foreground)]">mastery</div></div></div>
    <div className="mt-4 h-1.5 overflow-hidden rounded-full bg-[var(--muted)]"><div className="h-full rounded-full bg-[var(--primary)]" style={{ width: `${item.mastery_score * 100}%` }} /></div>
    <div className="mt-4 rounded-xl bg-[var(--muted)]/40 p-3"><h3 className="text-xs font-semibold">Why the system thinks this</h3><p className="mt-1.5 text-xs leading-5 text-[var(--muted-foreground)]">{explanation} Confidence is {Math.round(item.confidence * 100)}%. {humanizeReason(item.last_update_reason)}</p></div>
    <div className="mt-4 grid gap-4 sm:grid-cols-2"><Evidence title="Strength evidence" items={item.strengths} empty="No repeated strength evidence yet." /><Evidence title="Weakness evidence" items={item.weaknesses} empty="No specific weakness evidence recorded." /></div>
    <Evidence title="Repeated error patterns" items={item.error_patterns.map((value) => value.replaceAll("_", " "))} empty="No repeated error pattern detected." className="mt-4" />
    <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-[var(--border)] pt-4 text-xs"><div><dt className="text-[var(--muted-foreground)]">Last practiced</dt><dd className="mt-1 font-medium">{formatDate(item.last_practiced_at)}</dd></div><div><dt className="text-[var(--muted-foreground)]">Next review</dt><dd className="mt-1 font-medium">{formatDate(item.next_review_at)}</dd></div><div><dt className="text-[var(--muted-foreground)]">Evidence count</dt><dd className="mt-1 font-medium">{item.evidence_count}</dd></div><div><dt className="text-[var(--muted-foreground)]">Confidence</dt><dd className="mt-1 font-medium">{Math.round(item.confidence * 100)}%</dd></div></dl>
  </article>;
}

function Evidence({ title, items, empty, className = "" }: { title: string; items: string[]; empty: string; className?: string }) {
  return <div className={className}><h3 className="text-xs font-semibold">{title}</h3>{items.length ? <ul className="mt-2 space-y-1.5 text-xs leading-5">{items.slice(-3).map((item) => <li key={item} className="flex gap-2"><span aria-hidden>•</span><span>{item}</span></li>)}</ul> : <p className="mt-2 text-xs leading-5 text-[var(--muted-foreground)]">{empty}</p>}</div>;
}

function humanizeReason(reason: string) {
  const result = reason.match(/latest=(correct|partial|incorrect)/)?.[1];
  if (!result) return "More practice will make this judgment more reliable.";
  return `The latest answer was classified as ${result}.`;
}

function formatDate(value: string | null) { return value ? new Date(value).toLocaleDateString() : "Not available"; }
function pill(active: boolean) { return `rounded-full px-3 py-1.5 text-xs font-medium ${active ? "bg-[var(--primary)] text-[var(--primary-foreground)]" : "bg-[var(--muted)] text-[var(--muted-foreground)]"}`; }
