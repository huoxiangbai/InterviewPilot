"use client";

import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileText, Plus, Save, Upload, X } from "lucide-react";

import {
  ErrorState,
  InterviewPage,
  LoadingState,
  cardClass,
} from "@/components/interview/InterviewPage";
import Button from "@/components/ui/Button";
import {
  getCandidateContext,
  parseJobDescription,
  saveJobDescription,
  saveResume,
  uploadResume,
  type JobDescriptionProfile,
  type ProjectExperience,
  type ResumeProfile,
} from "@/lib/interview-api";

type Busy = "resume-upload" | "resume-save" | "jd-parse" | "jd-save" | null;

const inputClass =
  "w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-sm outline-none transition focus:border-[var(--foreground)]/40";

function lines(value: string): string[] {
  return value.split(/\n|,/).map((item) => item.trim()).filter(Boolean);
}

function emptyProject(): ProjectExperience {
  return {
    name: "",
    role: "",
    summary: "",
    technologies: [],
    responsibilities: [],
    decisions: [],
    challenges: [],
    outcomes: [],
    metrics: [],
  };
}

export default function MaterialsPage() {
  const [resume, setResume] = useState<ResumeProfile | null>(null);
  const [job, setJob] = useState<JobDescriptionProfile | null>(null);
  const [jdText, setJdText] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const context = await getCandidateContext();
      setResume(context.resume);
      setJob(context.job_description);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load candidate context.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => void load(), [load]);

  const run = async (kind: Busy, task: () => Promise<void>) => {
    setBusy(kind);
    setError("");
    setNotice("");
    try {
      await task();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The operation failed.");
    } finally {
      setBusy(null);
    }
  };

  if (loading) return <LoadingState label="Loading your candidate context…" />;
  if (error && !resume && !job) return <ErrorState message={error} onRetry={() => void load()} />;

  return (
    <InterviewPage
      title="Resume & Target Job"
      description="Upload, review, and correct the evidence InterviewPilot will use to personalize questions. Nothing is saved only in this browser."
    >
      {(error || notice) && (
        <div className={`mb-5 rounded-xl border px-4 py-3 text-sm ${error ? "border-red-500/20 bg-red-500/5 text-red-700 dark:text-red-300" : "border-emerald-500/20 bg-emerald-500/5 text-emerald-700 dark:text-emerald-300"}`}>
          {error || notice}
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-2">
        <section className={cardClass}>
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="flex items-center gap-2 text-lg font-semibold"><FileText size={18} /> Resume</h2>
              <p className="mt-1 text-sm text-[var(--muted-foreground)]">PDF, DOCX, or text. AI extraction stays editable.</p>
            </div>
            <label className="cursor-pointer rounded-lg border border-[var(--border)] px-3 py-2 text-sm font-medium hover:bg-[var(--muted)]">
              <span className="flex items-center gap-2"><Upload size={15} /> {resume ? "Replace" : "Upload"}</span>
              <input
                className="sr-only"
                type="file"
                accept=".pdf,.docx,.txt,.md"
                disabled={busy !== null}
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (!file) return;
                  void run("resume-upload", async () => {
                    setResume(await uploadResume(file));
                    setNotice("Resume parsed and persisted. Review the fields below before continuing.");
                  });
                  event.currentTarget.value = "";
                }}
              />
            </label>
          </div>

          {busy === "resume-upload" && (
            <div className="mt-5 rounded-xl bg-[var(--muted)]/50 p-4">
              <div className="flex justify-between text-xs"><span>Uploading and parsing resume…</span><span>AI extraction</span></div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[var(--border)]"><div className="h-full w-2/3 animate-pulse rounded-full bg-[var(--primary)]" /></div>
            </div>
          )}

          {!resume ? (
            <div className="mt-6 rounded-xl border border-dashed border-[var(--border)] p-8 text-center text-sm text-[var(--muted-foreground)]">Upload a resume to create structured candidate evidence.</div>
          ) : (
            <ResumeEditor resume={resume} onChange={setResume} />
          )}

          {resume && (
            <Button
              className="mt-5 w-full"
              loading={busy === "resume-save"}
              disabled={busy !== null}
              icon={<Save size={15} />}
              onClick={() => void run("resume-save", async () => {
                setResume(await saveResume(resume));
                setNotice("Resume corrections saved to Candidate Context.");
              })}
            >Save resume corrections</Button>
          )}
        </section>

        <section className={cardClass}>
          <div>
            <h2 className="text-lg font-semibold">Target Job</h2>
            <p className="mt-1 text-sm text-[var(--muted-foreground)]">Paste the job description, then correct the extracted requirements.</p>
          </div>
          <label className="mt-5 block text-xs font-medium text-[var(--muted-foreground)]">Job description</label>
          <textarea
            className={`${inputClass} mt-2 min-h-40 resize-y`}
            value={jdText}
            onChange={(event) => setJdText(event.target.value)}
            placeholder="Paste the complete job description here…"
          />
          <Button
            className="mt-3 w-full"
            variant="secondary"
            loading={busy === "jd-parse"}
            disabled={busy !== null || !jdText.trim()}
            onClick={() => void run("jd-parse", async () => {
              setJob(await parseJobDescription(jdText));
              setNotice("Target job parsed and persisted. Review the extracted requirements.");
            })}
          >Extract job requirements</Button>

          {job ? <JobEditor job={job} onChange={setJob} /> : (
            <div className="mt-6 rounded-xl border border-dashed border-[var(--border)] p-8 text-center text-sm text-[var(--muted-foreground)]">No target job saved yet.</div>
          )}

          {job && (
            <Button
              className="mt-5 w-full"
              loading={busy === "jd-save"}
              disabled={busy !== null || !job.role.trim()}
              icon={<CheckCircle2 size={15} />}
              onClick={() => void run("jd-save", async () => {
                setJob(await saveJobDescription(job));
                setNotice("Target job corrections saved to Candidate Context.");
              })}
            >Save target job</Button>
          )}
        </section>
      </div>
    </InterviewPage>
  );
}

function ResumeEditor({ resume, onChange }: { resume: ResumeProfile; onChange: (value: ResumeProfile) => void }) {
  const update = <K extends keyof ResumeProfile>(key: K, value: ResumeProfile[K]) => onChange({ ...resume, [key]: value });
  const updateProject = (index: number, patch: Partial<ProjectExperience>) => update("projects", resume.projects.map((item, itemIndex) => itemIndex === index ? { ...item, ...patch } : item));
  return (
    <div className="mt-6 space-y-4">
      <Field label="Name" value={resume.name} onChange={(value) => update("name", value)} />
      <Field label="Headline" value={resume.headline} onChange={(value) => update("headline", value)} />
      <Field label="Experience summary" multiline value={resume.summary} onChange={(value) => update("summary", value)} />
      <div className="grid grid-cols-2 gap-3">
        <Field label="Experience level" value={resume.experience_level} onChange={(value) => update("experience_level", value)} />
        <Field label="Years" type="number" value={String(resume.years_of_experience)} onChange={(value) => update("years_of_experience", Number(value) || 0)} />
      </div>
      <Field label="Technology stack (comma or line separated)" value={resume.technology_stack.join(", ")} onChange={(value) => update("technology_stack", lines(value))} />
      <Field label="Roles / experience" value={resume.roles.join("\n")} multiline onChange={(value) => update("roles", lines(value))} />
      <Field label="Education" value={resume.education.join("\n")} multiline onChange={(value) => update("education", lines(value))} />
      <div className="flex items-center justify-between pt-2"><h3 className="text-sm font-semibold">Projects</h3><button className="flex items-center gap-1 text-xs font-medium" onClick={() => update("projects", [...resume.projects, emptyProject()])}><Plus size={13} /> Add</button></div>
      {resume.projects.map((project, index) => (
        <div key={`${project.name}-${index}`} className="relative space-y-3 rounded-xl border border-[var(--border)] p-4">
          <button aria-label="Remove project" className="absolute right-3 top-3 text-[var(--muted-foreground)]" onClick={() => update("projects", resume.projects.filter((_, itemIndex) => itemIndex !== index))}><X size={14} /></button>
          <div className="grid grid-cols-2 gap-3 pr-5"><Field label="Project" value={project.name} onChange={(value) => updateProject(index, { name: value })} /><Field label="Your role" value={project.role} onChange={(value) => updateProject(index, { role: value })} /></div>
          <Field label="Project evidence" multiline value={project.summary} onChange={(value) => updateProject(index, { summary: value })} />
          <Field label="Technologies" value={project.technologies.join(", ")} onChange={(value) => updateProject(index, { technologies: lines(value) })} />
        </div>
      ))}
    </div>
  );
}

function JobEditor({ job, onChange }: { job: JobDescriptionProfile; onChange: (value: JobDescriptionProfile) => void }) {
  const update = <K extends keyof JobDescriptionProfile>(key: K, value: JobDescriptionProfile[K]) => onChange({ ...job, [key]: value });
  return (
    <div className="mt-6 space-y-4 border-t border-[var(--border)] pt-5">
      <div className="grid grid-cols-2 gap-3"><Field label="Role" value={job.role} onChange={(value) => update("role", value)} /><Field label="Company" value={job.company} onChange={(value) => update("company", value)} /></div>
      <Field label="Responsibilities" multiline value={job.responsibilities.join("\n")} onChange={(value) => update("responsibilities", lines(value))} />
      <Field label="Must-have skills" multiline value={job.must_have_skills.join("\n")} onChange={(value) => update("must_have_skills", lines(value))} />
      <Field label="Preferred skills" multiline value={job.preferred_skills.join("\n")} onChange={(value) => update("preferred_skills", lines(value))} />
      <Field label="Experience requirements" multiline value={job.experience_requirements.join("\n")} onChange={(value) => update("experience_requirements", lines(value))} />
    </div>
  );
}

function Field({ label, value, onChange, multiline = false, type = "text" }: { label: string; value: string; onChange: (value: string) => void; multiline?: boolean; type?: string }) {
  return (
    <label className="block text-xs font-medium text-[var(--muted-foreground)]">
      {label}
      {multiline ? <textarea className={`${inputClass} mt-1.5 min-h-20 resize-y`} value={value} onChange={(event) => onChange(event.target.value)} /> : <input className={`${inputClass} mt-1.5`} type={type} value={value} onChange={(event) => onChange(event.target.value)} />}
    </label>
  );
}
