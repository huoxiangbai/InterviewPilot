"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowRight, Plus } from "lucide-react";

import {
  EmptyState,
  ErrorState,
  InterviewPage,
  LoadingState,
  cardClass,
} from "@/components/interview/InterviewPage";
import { listInterviews, type InterviewSession } from "@/lib/interview-api";

export default function InterviewHistoryPage() {
  const [sessions, setSessions] = useState<InterviewSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("all");
  const [type, setType] = useState("all");
  const [query, setQuery] = useState("");
  const [date, setDate] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setSessions(await listInterviews());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load interview history.");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => void load(), [load]);

  const filtered = useMemo(() => sessions.filter((session) => {
    const matchesStatus = status === "all" || session.stage === status;
    const matchesType = type === "all" || session.session_type === type;
    const needle = query.trim().toLocaleLowerCase();
    const matchesQuery = !needle || [session.target_role, ...session.topics]
      .some((value) => value.toLocaleLowerCase().includes(needle));
    const matchesDate = !date || session.updated_at.slice(0, 10) === date;
    return matchesStatus && matchesType && matchesQuery && matchesDate;
  }), [date, query, sessions, status, type]);

  return (
    <InterviewPage
      title="Interview History"
      description="Filter persisted sessions, recover interruptions, or inspect evidence and learning changes."
      actions={<Link href="/interview/new" className="inline-flex items-center gap-2 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)]"><Plus size={15} /> New interview</Link>}
    >
      <section className={`${cardClass} mb-5 grid gap-3 md:grid-cols-4`} aria-label="Interview filters">
        <FilterSelect label="Completion status" value={status} onChange={setStatus} options={[
          ["all", "All statuses"], ["COMPLETED", "Completed"], ["WAITING_ANSWER", "In progress"], ["FAILED", "Failed"],
        ]} />
        <FilterSelect label="Interview type" value={type} onChange={setType} options={[
          ["all", "All types"], ["mock_technical", "Technical"], ["project_interview", "Project"], ["system_design", "System design"],
        ]} />
        <label className="text-xs font-medium text-[var(--muted-foreground)]">Role or topic
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="JVM, Redis, Backend…" className="mt-1.5 w-full rounded-lg border border-[var(--border)] bg-transparent px-3 py-2 text-sm text-[var(--foreground)]" />
        </label>
        <label className="text-xs font-medium text-[var(--muted-foreground)]">Date
          <input type="date" value={date} onChange={(event) => setDate(event.target.value)} className="mt-1.5 w-full rounded-lg border border-[var(--border)] bg-transparent px-3 py-2 text-sm text-[var(--foreground)]" />
        </label>
      </section>

      {loading ? <LoadingState /> : error ? <ErrorState message={error} onRetry={() => void load()} /> : sessions.length === 0 ? <EmptyState title="No interviews yet" description="Create your first technical or project interview." href="/interview/new" action="Start mock interview" /> : filtered.length === 0 ? <EmptyState title="No matching sessions" description="Change or clear the filters to see more persisted interview activity." /> : (
        <div className="space-y-3">{filtered.map((session) => {
          const href = session.stage === "COMPLETED" ? `/interview/${session.id}/result` : `/interview/${session.id}`;
          const mainQuestions = session.questions.filter((question) => !question.parent_question_id).length;
          const followUps = session.questions.length - mainQuestions;
          return <Link key={session.id} href={href} className={`${cardClass} flex items-center justify-between gap-4 transition hover:border-[var(--foreground)]/20`}>
            <div>
              <div className="flex flex-wrap items-center gap-2"><h2 className="font-semibold">{session.target_role || "Mock Interview"}</h2><span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10px] font-semibold">{session.stage}</span></div>
              <p className="mt-2 text-xs text-[var(--muted-foreground)]">{session.session_type.replaceAll("_", " ")} · {session.difficulty} · {mainQuestions} main / {followUps} follow-up · {new Date(session.updated_at).toLocaleString()}</p>
              {session.topics.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{session.topics.map((topic) => <span key={topic} className="rounded bg-[var(--muted)] px-2 py-1 text-[10px]">{topic}</span>)}</div>}
              {session.stage === "FAILED" && <p className="mt-2 text-xs text-red-600">{session.failure_message || "This session was interrupted."}</p>}
            </div><ArrowRight size={17} className="shrink-0 text-[var(--muted-foreground)]" />
          </Link>;
        })}</div>
      )}
    </InterviewPage>
  );
}

function FilterSelect({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: string[][] }) {
  return <label className="text-xs font-medium text-[var(--muted-foreground)]">{label}<select value={value} onChange={(event) => onChange(event.target.value)} className="mt-1.5 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-sm text-[var(--foreground)]">{options.map(([optionValue, optionLabel]) => <option key={optionValue} value={optionValue}>{optionLabel}</option>)}</select></label>;
}
