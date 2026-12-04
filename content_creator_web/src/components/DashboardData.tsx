import Link from "next/link";
import StatusBadge from "@/components/StatusBadge";
import { getJobs, type JobStatus } from "@/lib/api";

const CARDS: { label: string; status: JobStatus | "all" }[] = [
  { label: "Total jobs", status: "all" },
  { label: "Running", status: "running" },
  { label: "Needs approval", status: "awaiting_approval" },
  { label: "Completed", status: "completed" },
  { label: "Failed", status: "failed" },
];

function formatDate(iso: string) {
  return new Date(iso).toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  });
}

/** Fetches live job data on every request; render inside <Suspense>. */
export default async function DashboardData() {
  const { jobs, error } = await getJobs();
  const count = (status: JobStatus | "all") =>
    status === "all" ? jobs.length : jobs.filter((j) => j.status === status).length;

  return (
    <>
      {error && (
        <div
          role="alert"
          className="rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
        >
          {error}. Start the backend with <code className="font-mono">uv run serve</code>.
        </div>
      )}

      <section className="grid grid-cols-2 gap-4 lg:grid-cols-5" aria-label="Job statistics">
        {CARDS.map((card) => (
          <div
            key={card.label}
            className="rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
          >
            <div className="text-sm text-slate-500 dark:text-slate-400">{card.label}</div>
            <div className="mt-1 text-3xl font-semibold">{count(card.status)}</div>
          </div>
        ))}
      </section>

      <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <h2 className="border-b border-slate-200 px-4 py-3 font-semibold dark:border-slate-800">
          Recent jobs
        </h2>
        {jobs.length === 0 ? (
          <p className="px-4 py-8 text-center text-sm text-slate-500 dark:text-slate-400">
            No jobs yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs text-slate-500 uppercase dark:text-slate-400">
                <tr>
                  <th className="px-4 py-2 font-medium">ID</th>
                  <th className="px-4 py-2 font-medium">Topic</th>
                  <th className="px-4 py-2 font-medium">Status</th>
                  <th className="px-4 py-2 font-medium">Length</th>
                  <th className="px-4 py-2 font-medium">Created (UTC)</th>
                </tr>
              </thead>
              <tbody>
                {jobs.slice(0, 10).map((job) => (
                  <tr
                    key={job.id}
                    className="border-t border-slate-100 dark:border-slate-800"
                  >
                    <td className="px-4 py-3 font-mono text-xs whitespace-nowrap">
                      <Link
                        href={`/jobs/${job.id}`}
                        className="text-red-700 hover:underline dark:text-red-300"
                      >
                        {job.id}
                      </Link>
                    </td>
                    <td className="px-4 py-3 font-medium">
                      <Link href={`/jobs/${job.id}`} className="hover:underline">
                        {job.request.topic}
                      </Link>
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={job.status} />
                    </td>
                    <td className="px-4 py-3">{job.request.duration_minutes} min</td>
                    <td className="px-4 py-3 whitespace-nowrap text-slate-500 dark:text-slate-400">
                      {formatDate(job.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
