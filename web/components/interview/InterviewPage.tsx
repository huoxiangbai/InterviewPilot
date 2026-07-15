import Link from "next/link";
import { AlertCircle, Inbox, Loader2, RotateCcw } from "lucide-react";

import Button from "@/components/ui/Button";

export function InterviewPage({
  title,
  description,
  actions,
  children,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="h-full overflow-y-auto bg-[var(--background)]">
      <div className="mx-auto w-full max-w-6xl px-6 py-7 lg:px-10">
        <header className="mb-7 flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="font-serif text-3xl font-semibold tracking-tight">{title}</h1>
            {description && (
              <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--muted-foreground)]">
                {description}
              </p>
            )}
          </div>
          {actions}
        </header>
        {children}
      </div>
    </div>
  );
}

export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex min-h-64 items-center justify-center gap-2 text-sm text-[var(--muted-foreground)]">
      <Loader2 className="h-5 w-5 animate-spin" />
      {label}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center rounded-2xl border border-red-500/20 bg-red-500/5 p-8 text-center">
      <AlertCircle className="mb-3 h-7 w-7 text-red-500" />
      <p className="max-w-lg text-sm text-red-700 dark:text-red-300">{message}</p>
      <Button className="mt-5" variant="secondary" icon={<RotateCcw size={15} />} onClick={onRetry}>
        Retry
      </Button>
    </div>
  );
}

export function EmptyState({
  title,
  description,
  href,
  action,
}: {
  title: string;
  description: string;
  href?: string;
  action?: string;
}) {
  return (
    <div className="flex min-h-64 flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--border)] p-8 text-center">
      <Inbox className="mb-3 h-7 w-7 text-[var(--muted-foreground)]" />
      <h2 className="text-base font-semibold">{title}</h2>
      <p className="mt-2 max-w-md text-sm text-[var(--muted-foreground)]">{description}</p>
      {href && action && (
        <Link href={href} className="mt-5 rounded-lg bg-[var(--primary)] px-4 py-2 text-sm font-medium text-[var(--primary-foreground)]">
          {action}
        </Link>
      )}
    </div>
  );
}

export const cardClass =
  "rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 shadow-sm";

