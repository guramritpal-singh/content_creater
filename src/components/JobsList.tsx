import Link from "next/link";
import AutoRefresh from "@/components/AutoRefresh";
import StatusBadge from "@/components/StatusBadge";
import { getJobs } from "@/lib/api";

export function formatDate(iso: string) {
  return new Date(iso).toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  });
}

/** All jobs with links to their detail pages; render inside <Suspense>. */
export default async function JobsList() {
  const { jobs, error } = await getJobs();
  const active = jobs.some((j) => j.status === "queued" || j.status === "running");

  return (
    <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
      <AutoRefresh active={active} />
      <h2 className="border-b border-slate-200 px-4 py-3 font-semibold dark:border-slate-800">
        All jobs
      </h2>
      {error && (
        <p role="alert" className="px-4 py-3 text-sm text-amber-700 dark:text-amber-300">
          {error}. Start the backend with <code className="font-mono">uv run serve</code>.
        </p>
      )}
      {jobs.length === 0 && !error ? (
        <p className="px-4 py-8 text-center text-sm text-slate-500 dark:text-slate-400">
          No jobs yet. Start one above.
        </p>
      ) : (
        <ul>
          {jobs.map((job) => (
            <li
              key={job.id}
              className="border-t border-slate-100 first:border-t-0 dark:border-slate-800"
            >
              <Link
                href={`/jobs/${job.id}`}
                className="flex items-center justify-between gap-3 px-4 py-3 text-sm hover:bg-slate-50 dark:hover:bg-slate-800"
              >
                <span className="min-w-0">
                  <span className="block truncate font-medium">{job.request.topic}</span>
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    {job.request.duration_minutes} min · {formatDate(job.created_at)} UTC
                  </span>
                </span>
                <StatusBadge status={job.status} />
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
