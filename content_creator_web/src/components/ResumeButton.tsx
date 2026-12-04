import { decideJobAction } from "@/app/jobs/actions";
import type { Job } from "@/lib/api";

/** Continues a failed or stopped job from its first unfinished step; finished steps are not repeated. */
export default function ResumeButton({ job }: { job: Job }) {
  const from = job.steps?.find((s) => s.key === job.resume_from);

  return (
    <form action={decideJobAction.bind(null, job.id, "resume")} className="flex flex-col gap-1">
      <button
        type="submit"
        className="w-fit rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700"
      >
        ▶ Resume{from ? ` from: ${from.label}` : ""}
      </button>
      <span className="text-xs text-slate-500 dark:text-slate-400">
        Steps that already finished are kept and won&apos;t run (or be billed) again.
        {job.resume_count ? ` Resumed ${job.resume_count}× so far.` : ""}
      </span>
    </form>
  );
}
