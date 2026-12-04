"use client";

import { useTransition } from "react";
import { decideJobAction } from "@/app/jobs/actions";
import type { Job } from "@/lib/api";

/** Stops a queued or running job. A running one finishes its current step or scene first. */
export default function StopButton({ job }: { job: Job }) {
  const [pending, start] = useTransition();
  const stopping = pending || job.stopping;

  return (
    <div className="flex flex-col gap-1">
      <button
        type="button"
        disabled={stopping}
        onClick={() => {
          if (
            !window.confirm(
              "Stop this job? It finishes the step or scene it is on, keeps everything already done, and you can resume it later.",
            )
          ) {
            return;
          }
          start(async () => {
            await decideJobAction(job.id, "stop");
          });
        }}
        className="w-fit rounded-md border border-red-300 px-3 py-1.5 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60 dark:border-red-800 dark:text-red-300 dark:hover:bg-red-950"
      >
        {stopping ? "Stopping…" : "■ Stop job"}
      </button>
      {stopping && (
        <span className="text-xs text-slate-500 dark:text-slate-400">
          Finishing the current step or scene. What is already done is kept.
        </span>
      )}
    </div>
  );
}
