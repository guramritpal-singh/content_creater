"use client";

import { useActionState } from "react";
import { rerunJobAction, type FormState } from "@/app/jobs/actions";

/** Starts a fresh job with this job's topic, audience, length and options. */
export default function RerunButton({ jobId }: { jobId: string }) {
  const [state, action, pending] = useActionState<FormState, FormData>(
    rerunJobAction.bind(null, jobId),
    { error: null },
  );

  return (
    <form action={action} className="flex flex-wrap items-center gap-3">
      <button
        type="submit"
        disabled={pending}
        className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-100 disabled:opacity-60 dark:border-slate-600 dark:hover:bg-slate-800"
      >
        {pending ? "Starting…" : "↻ Re-run"}
      </button>
      {state.error && (
        <span role="alert" className="text-sm text-red-600 dark:text-red-400">
          {state.error}
        </span>
      )}
    </form>
  );
}
