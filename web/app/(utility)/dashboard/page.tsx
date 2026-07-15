"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, BriefcaseBusiness, Building2, Gauge, Target } from "lucide-react";

import { ErrorState, InterviewPage, LoadingState, cardClass } from "@/components/interview/InterviewPage";
import { getInterviewDashboard, type InterviewDashboard } from "@/lib/interview-api";

export default function DashboardPage() {
  const [dashboard, setDashboard] = useState<InterviewDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setDashboard(await getInterviewDashboard());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load InterviewPilot.");
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => void load(), [load]);
  if (loading) return <LoadingState label="Loading InterviewPilot…" />;
  if (error || !dashboard) return <ErrorState message={error || "Dashboard unavailable."} onRetry={() => void load()} />;

  const { candidate_goal: goal, current_focus: focus, interview_activity: activity, competency_overview: overview, next_action: next } = dashboard;
  return <InterviewPage title="Dashboard" description="A live summary of your saved goal, interview activity, and evaluated competency evidence.">
    <section>
      <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]">Candidate goal</h2>
      <div className="grid gap-4 md:grid-cols-3"><GoalCard icon={<BriefcaseBusiness size={18} />} label="Target role" value={goal.target_role || "Not set"} /><GoalCard icon={<Building2 size={18} />} label="Target company" value={goal.target_company || "Not set"} /><GoalCard icon={<Gauge size={18} />} label="Experience level" value={goal.experience_level || "Not set"} /></div>
    </section>

    <section className={`${cardClass} mt-6 border-[var(--primary)]/30`}>
      <div className="flex items-start gap-3"><Target size={21} className="mt-0.5 shrink-0 text-[var(--primary)]" /><div><div className="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground)]">Next action</div><h2 className="mt-1 text-xl font-semibold">{next.title}</h2><p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--muted-foreground)]">{next.reason}</p><Link href={`/interview/new${next.topic ? `?topic=${encodeURIComponent(next.topic)}` : ""}`} className="mt-4 inline-flex items-center gap-2 text-sm font-semibold">Configure practice <ArrowRight size={14} /></Link></div></div>
    </section>

    <div className="mt-6 grid gap-6 lg:grid-cols-2">
      <section className={cardClass}><h2 className="text-lg font-semibold">Current focus</h2>{focus.weak_topics.length ? <div className="mt-3 flex flex-wrap gap-2">{focus.weak_topics.map((topic) => <span key={topic} className="rounded-full bg-[var(--muted)] px-3 py-1.5 text-xs">{topic}</span>)}</div> : <p className="mt-2 text-sm text-[var(--muted-foreground)]">Complete interviews to establish weak topics.</p>}<div className="mt-4 space-y-3">{focus.recommended_actions.map((action) => <div key={`${action.source}-${action.title}`} className="rounded-xl border border-[var(--border)] p-3"><div className="text-sm font-medium">{action.title}</div><p className="mt-1 text-xs leading-5 text-[var(--muted-foreground)]">{action.reason}</p></div>)}</div></section>
      <section className={cardClass}><div className="flex items-center justify-between"><h2 className="text-lg font-semibold">Interview activity</h2><span className="text-sm font-semibold">{activity.completed_interviews} completed</span></div>{activity.recent_sessions.length ? <div className="mt-4 divide-y divide-[var(--border)]">{activity.recent_sessions.map((session) => <Link key={session.id} href={session.stage === "COMPLETED" ? `/interview/${session.id}/result` : `/interview/${session.id}`} className="flex items-center justify-between gap-3 py-3 text-sm"><span><span className="font-medium">{session.target_role || "Mock Interview"}</span><span className="mt-0.5 block text-xs text-[var(--muted-foreground)]">{new Date(session.updated_at).toLocaleDateString()} · {session.topics.join(", ") || session.session_type.replaceAll("_", " ")}</span></span><span className="text-xs text-[var(--muted-foreground)]">{session.stage}</span></Link>)}</div> : <p className="mt-3 text-sm text-[var(--muted-foreground)]">No interview activity yet.</p>}</section>
    </div>

    <section className="mt-6"><div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-semibold">Competency overview</h2><Link href="/progress" className="text-sm font-medium">View explanations</Link></div><div className="grid gap-4 lg:grid-cols-2"><CompetencyList title="Top strengths" items={overview.top_strengths} empty="No strength has enough evaluated evidence yet." /><CompetencyList title="Main weaknesses" items={overview.main_weaknesses} empty="No weakness has enough evaluated evidence yet." /></div></section>
  </InterviewPage>;
}

function GoalCard({ icon, label, value }: { icon: React.ReactNode; label: string; value: string }) { return <div className={cardClass}><div className="flex items-center gap-2 text-xs font-medium text-[var(--muted-foreground)]">{icon}{label}</div><div className="mt-3 truncate text-lg font-semibold">{value}</div></div>; }
function CompetencyList({ title, items, empty }: { title: string; items: InterviewDashboard["competency_overview"]["top_strengths"]; empty: string }) { return <div className={cardClass}><h3 className="font-semibold">{title}</h3>{items.length ? <div className="mt-3 space-y-3">{items.map((item) => <div key={item.id}><div className="flex justify-between text-sm"><span>{item.topic}</span><span className="font-semibold">{Math.round(item.mastery_score * 100)}%</span></div><p className="mt-1 text-xs text-[var(--muted-foreground)]">{item.evidence_count} evidence point{item.evidence_count === 1 ? "" : "s"}; confidence {Math.round(item.confidence * 100)}%</p></div>)}</div> : <p className="mt-3 text-sm text-[var(--muted-foreground)]">{empty}</p>}</div>; }
