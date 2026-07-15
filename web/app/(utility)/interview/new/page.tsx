"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Briefcase, Code2, Network } from "lucide-react";

import { InterviewPage, cardClass } from "@/components/interview/InterviewPage";
import Button from "@/components/ui/Button";
import {
  createInterview,
  getCandidateContext,
  type CreateInterviewInput,
} from "@/lib/interview-api";

const inputClass = "w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-sm outline-none focus:border-[var(--foreground)]/40";

const types = [
  { value: "mock_technical", label: "Technical Interview", description: "Core concepts, engineering trade-offs, and applied technical depth.", icon: Code2, disabled: false },
  { value: "project_interview", label: "Project Interview", description: "Ownership, decisions, incidents, impact, and lessons from your projects.", icon: Briefcase, disabled: false },
  { value: "system_design", label: "System Design", description: "Architecture and scale scenarios — coming in a later release.", icon: Network, disabled: true },
] as const;

export default function NewInterviewPage() {
  const router = useRouter();
  const [form, setForm] = useState<CreateInterviewInput>({
    session_type: "mock_technical",
    target_role: "",
    difficulty: "medium",
    topics: [],
    max_questions: 5,
    max_follow_ups: 2,
  });
  const [topicText, setTopicText] = useState("");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getCandidateContext().then((context) => {
      const role = context.job_description?.role || context.profile?.target_role || "";
      const topics = context.job_match?.priority_topics ?? context.job_description?.must_have_skills ?? [];
      setForm((current) => ({ ...current, target_role: current.target_role || role, topics: current.topics.length ? current.topics : topics.slice(0, 5) }));
      setTopicText((current) => current || topics.slice(0, 5).join(", "));
    }).catch(() => undefined);
  }, []);

  const create = async () => {
    if (!form.target_role.trim()) {
      setError("Add a target role before starting the interview.");
      return;
    }
    setCreating(true);
    setError("");
    try {
      const session = await createInterview({
        ...form,
        topics: topicText.split(/,|\n/).map((topic) => topic.trim()).filter(Boolean),
      });
      router.push(`/interview/${session.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create the interview.");
      setCreating(false);
    }
  };

  return (
    <InterviewPage title="Mock Interview" description="Configure a focused session. The backend workflow controls questions, follow-ups, evaluation, and completion.">
      <div className="mx-auto max-w-3xl space-y-6">
        {error && <div className="rounded-xl border border-red-500/20 bg-red-500/5 px-4 py-3 text-sm text-red-700 dark:text-red-300">{error}</div>}
        <section className={cardClass}>
          <h2 className="text-sm font-semibold">Interview type</h2>
          <div className="mt-3 grid gap-3 md:grid-cols-3">
            {types.map((type) => {
              const active = form.session_type === type.value;
              return (
                <button
                  key={type.value}
                  type="button"
                  disabled={type.disabled}
                  onClick={() => setForm({ ...form, session_type: type.value })}
                  className={`rounded-xl border p-4 text-left transition ${active ? "border-[var(--primary)] bg-[var(--primary)]/5" : "border-[var(--border)] hover:bg-[var(--muted)]/50"} disabled:cursor-not-allowed disabled:opacity-50`}
                >
                  <type.icon size={18} />
                  <div className="mt-3 text-sm font-semibold">{type.label}</div>
                  <div className="mt-1 text-xs leading-5 text-[var(--muted-foreground)]">{type.description}</div>
                  {type.disabled && <span className="mt-2 inline-block rounded-full bg-[var(--muted)] px-2 py-0.5 text-[10px]">Coming soon</span>}
                </button>
              );
            })}
          </div>
        </section>

        <section className={`${cardClass} grid gap-5 md:grid-cols-2`}>
          <label className="text-xs font-medium text-[var(--muted-foreground)]">Target role<input className={`${inputClass} mt-1.5`} value={form.target_role} onChange={(event) => setForm({ ...form, target_role: event.target.value })} placeholder="Backend Engineer" /></label>
          <label className="text-xs font-medium text-[var(--muted-foreground)]">Difficulty<select className={`${inputClass} mt-1.5`} value={form.difficulty} onChange={(event) => setForm({ ...form, difficulty: event.target.value as CreateInterviewInput["difficulty"] })}><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></select></label>
          <label className="md:col-span-2 text-xs font-medium text-[var(--muted-foreground)]">Topics<textarea className={`${inputClass} mt-1.5 min-h-24 resize-y`} value={topicText} onChange={(event) => setTopicText(event.target.value)} placeholder="Java, distributed systems, project ownership" /><span className="mt-1 block font-normal">Separate topics with commas or new lines.</span></label>
          <label className="text-xs font-medium text-[var(--muted-foreground)]">Question count<select className={`${inputClass} mt-1.5`} value={form.max_questions} onChange={(event) => setForm({ ...form, max_questions: Number(event.target.value) })}>{[3, 5, 8, 10].map((count) => <option key={count} value={count}>{count} questions</option>)}</select></label>
          <label className="text-xs font-medium text-[var(--muted-foreground)]">Follow-up limit<select className={`${inputClass} mt-1.5`} value={form.max_follow_ups} onChange={(event) => setForm({ ...form, max_follow_ups: Number(event.target.value) })}>{[0, 1, 2, 3].map((count) => <option key={count} value={count}>{count}</option>)}</select></label>
        </section>
        <Button className="w-full" size="lg" loading={creating} onClick={() => void create()}>Create and enter interview</Button>
      </div>
    </InterviewPage>
  );
}
