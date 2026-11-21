import Link from "next/link";
import { notFound } from "next/navigation";
import AutoRefresh from "@/components/AutoRefresh";
import { formatDate } from "@/components/JobsList";
import RerunButton from "@/components/RerunButton";
import ReviewPanel from "@/components/ReviewPanel";
import StatusBadge from "@/components/StatusBadge";
import StepList from "@/components/StepList";
import { getJob } from "@/lib/api";

function fileUrl(id: string, file: string, download = false) {
  const path = file.split("/").map(encodeURIComponent).join("/");
  return `/api/jobs/${encodeURIComponent(id)}/files/${path}${download ? "?download" : ""}`;
}

/** Live detail for one job; render inside <Suspense>. */
export default async function JobDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { job, error } = await getJob(id);

  if (error) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error}. Start the backend with <code className="font-mono">uv run serve</code>.
      </p>
    );
  }
  if (!job) notFound();

  const active = job.status === "queued" || job.status === "running";
  const files = job.files ?? [];
  const video = files.find((f) => f === "video/final.mp4");

  return (
    <div className="space-y-6">
      <AutoRefresh active={active} />

      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">{job.request.topic}</h1>
        <StatusBadge status={job.status} />
      </div>
      <p className="text-sm text-slate-500 dark:text-slate-400">
        <span className="font-mono">{job.id}</span> · {job.request.audience} ·{" "}
        {job.request.duration_minutes} min · created {formatDate(job.created_at)} UTC
      </p>

      {!active && job.status !== "awaiting_approval" && <RerunButton jobId={job.id} />}

      {job.steps && job.steps.length > 0 && <StepList steps={job.steps} />}

      {job.status === "awaiting_approval" && <ReviewPanel job={job} />}

      {job.status === "rejected" && (
        <p className="text-sm text-slate-600 dark:text-slate-300">
          You rejected this draft. The script and storyboard are still available below.
        </p>
      )}

      {job.error && (
        <div
          role="alert"
          className="rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
        >
          {job.error}
        </div>
      )}

      {video && (
        <video
          controls
          preload="metadata"
          src={fileUrl(job.id, video)}
          className="w-full rounded-lg bg-black"
        />
      )}

      {files.length > 0 && (
        <section className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <h2 className="border-b border-slate-200 px-4 py-3 font-semibold dark:border-slate-800">
            Files
          </h2>
          <ul>
            {files.map((file) => (
              <li
                key={file}
                className="flex items-center justify-between gap-3 border-t border-slate-100 px-4 py-2 text-sm first:border-t-0 dark:border-slate-800"
              >
                <a
                  href={fileUrl(job.id, file)}
                  target="_blank"
                  rel="noreferrer"
                  className="truncate font-mono text-red-700 hover:underline dark:text-red-300"
                >
                  {file}
                </a>
                <a
                  href={fileUrl(job.id, file, true)}
                  className="shrink-0 text-slate-500 hover:underline dark:text-slate-400"
                >
                  Download
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Link href="/jobs" className="inline-block text-sm text-red-700 hover:underline dark:text-red-300">
        ← All jobs
      </Link>
    </div>
  );
}
