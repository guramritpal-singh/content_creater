import type { Step, StepStatus } from "@/lib/api";

function StepIcon({ status }: { status: StepStatus }) {
  const base = "flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold";
  switch (status) {
    case "done":
      return <span className={`${base} bg-green-600 text-white`}>✓</span>;
    case "running":
      return (
        <span
          className={`${base} animate-spin border-2 border-blue-600 border-t-transparent`}
          aria-hidden="true"
        />
      );
    case "failed":
      return <span className={`${base} bg-red-600 text-white`}>✕</span>;
    case "skipped":
      return (
        <span className={`${base} bg-slate-200 text-slate-500 dark:bg-slate-700`}>–</span>
      );
    default:
      return (
        <span className={`${base} border-2 border-slate-300 dark:border-slate-600`} />
      );
  }
}

const LABEL_STYLE: Record<StepStatus, string> = {
  done: "text-slate-900 dark:text-slate-100",
  running: "font-medium text-blue-700 dark:text-blue-300",
  failed: "font-medium text-red-700 dark:text-red-300",
  skipped: "text-slate-400 line-through dark:text-slate-500",
  pending: "text-slate-500 dark:text-slate-400",
};

export default function StepList({ steps }: { steps: Step[] }) {
  return (
    <section
      aria-label="Progress"
      className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
    >
      <h2 className="mb-3 font-semibold">Progress</h2>
      <ol className="space-y-3">
        {steps.map((step) => (
          <li key={step.key} className="flex items-start gap-3 text-sm">
            <StepIcon status={step.status} />
            <div className="min-w-0">
              <span className={LABEL_STYLE[step.status]}>{step.label}</span>
              {step.attempts > 1 && (
                <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                  attempt {step.attempts}
                </span>
              )}
              {step.detail && (
                <span className="block text-xs text-slate-500 dark:text-slate-400">
                  {step.detail}
                </span>
              )}
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}
