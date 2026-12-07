import Link from "next/link";
import { notFound } from "next/navigation";
import AudioReviewPanel from "@/components/AudioReviewPanel";
import AutoRefresh from "@/components/AutoRefresh";
import JobLogs from "@/components/JobLogs";
import { formatDate } from "@/components/JobsList";
import RerunButton from "@/components/RerunButton";
import ResumeButton from "@/components/ResumeButton";
import ReviewPanel from "@/components/ReviewPanel";
import StatusBadge from "@/components/StatusBadge";
import StepList from "@/components/StepList";
import StopButton from "@/components/StopButton";
import VisualsGallery from "@/components/VisualsGallery";
import { getJob } from "@/lib/api";
import { fileUrl } from "@/lib/files";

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
  // An audio-only job has no video, so the narration is its result.
  const narration = video ? undefined : files.find((f) => f === "audio/narration.mp3");
  const hasSteps = Boolean(job.steps && job.steps.length > 0);

  return (
    <div className="space-y-6">
      <AutoRefresh active={active} />

      {/* Summary and actions, full width */}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-2xl font-semibold">{job.request.topic}</h1>
          <StatusBadge status={job.status} />
        </div>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          <span className="font-mono">{job.id}</span> · {job.request.audience} ·{" "}
          {job.request.duration_minutes} min
          {job.request.visuals_model && (
            <>
              {" "}· model <span className="font-mono">{job.request.visuals_model}</span>
            </>
          )}{" "}
          · created {formatDate(job.created_at)} UTC
        </p>

        {job.request.notes && (
          <details className="rounded-md border border-slate-200 text-sm dark:border-slate-700">
            <summary className="cursor-pointer px-3 py-2 font-medium">
              Specifics for this video
            </summary>
            <p className="border-t border-slate-200 px-3 py-2 whitespace-pre-line dark:border-slate-700">
              {job.request.notes}
            </p>
          </details>
        )}

        {job.request.conversation && job.request.conversation.length > 0 && (
          <details className="rounded-md border border-slate-200 text-sm dark:border-slate-700">
            <summary className="cursor-pointer px-3 py-2 font-medium">
              Planning chat for this video
              <span className="ml-2 text-xs font-normal text-slate-500 dark:text-slate-400">
                {job.request.conversation.length} messages
              </span>
            </summary>
            <ul className="space-y-2 border-t border-slate-200 px-3 py-3 dark:border-slate-700">
              {job.request.conversation.map((m, i) => (
                <li key={i} className={m.role === "user" ? "flex justify-end" : "flex"}>
                  <span
                    className={`max-w-[85%] rounded-2xl px-3 py-1.5 whitespace-pre-wrap ${
                      m.role === "user"
                        ? "bg-red-600 text-white"
                        : "bg-slate-100 dark:bg-slate-800"
                    }`}
                  >
                    {m.content}
                  </span>
                </li>
              ))}
            </ul>
          </details>
        )}

        {(job.status === "queued" || job.status === "running") && <StopButton job={job} />}

        {job.status === "cancelled" && (
          <p className="text-sm text-slate-600 dark:text-slate-300">
            You stopped this job. Everything it finished is kept, and you can continue below.
          </p>
        )}

        {job.status === "completed" && video && (
          <Link
            href={`/publish/${job.id}`}
            className="inline-flex w-fit items-center gap-2 rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700"
          >
            Publish this video →
          </Link>
        )}

        {job.resumable && <ResumeButton job={job} />}

        {!active && job.status !== "awaiting_approval" && <RerunButton jobId={job.id} />}

        {job.error && (
          <div
            role="alert"
            className="rounded-md border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
          >
            {job.error}
          </div>
        )}

        {job.status === "rejected" && (
          <p className="text-sm text-slate-600 dark:text-slate-300">
            You rejected this draft. The script and storyboard are still available in Files.
          </p>
        )}
      </div>

      {/* Whatever the job is waiting on is the main action, so it gets the full width */}
      {job.status === "awaiting_approval" &&
        (job.awaiting_step === "audio_review" ? (
          <AudioReviewPanel job={job} />
        ) : (
          <ReviewPanel job={job} />
        ))}

      {/* Progress on the left; the video with its Files panel beside it on the right */}
      <div className="grid gap-6 lg:grid-cols-[22rem_minmax(0,1fr)] lg:items-start">
        <div>{hasSteps && <StepList steps={job.steps!} />}</div>

        <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
          {video && (
            <video
              controls
              preload="metadata"
              src={fileUrl(job.id, video)}
              className="aspect-video w-full min-w-0 flex-1 rounded-lg bg-black"
            />
          )}

          {narration && job.status !== "awaiting_approval" && (
            <div className="min-w-0 flex-1 space-y-2 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <h2 className="text-sm font-semibold">Narration</h2>
              <audio
                controls
                preload="metadata"
                src={fileUrl(job.id, narration)}
                className="w-full"
                aria-label="Narration"
              />
            </div>
          )}

          {files.length === 0 ? (
            <p
              className={`rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm text-slate-500 lg:shrink-0 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-400 ${
                video ? "lg:w-64" : "lg:flex-1"
              }`}
            >
              {active ? "Files appear here as each step finishes." : "No files."}
            </p>
          ) : (
            /* Closed by default; click the heading to open the list. The browser keeps it
               open or closed across the page's automatic refreshes. */
            <details
              className={`group rounded-lg border border-slate-200 bg-white lg:shrink-0 dark:border-slate-800 dark:bg-slate-900 ${
                video ? "lg:w-36 lg:open:w-64" : "lg:flex-1"
              }`}
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-3 font-semibold [&::-webkit-details-marker]:hidden">
                <span>
                  Files
                  <span className="ml-2 text-xs font-normal text-slate-500 dark:text-slate-400">
                    {files.length}
                  </span>
                </span>
                <span
                  aria-hidden="true"
                  className="text-slate-400 transition-transform group-open:rotate-90"
                >
                  ▸
                </span>
              </summary>
              <ul className="max-h-[28rem] overflow-y-auto border-t border-slate-200 dark:border-slate-800">
                {files.map((file) => (
                  <li
                    key={file}
                    className="flex items-center justify-between gap-2 border-t border-slate-100 px-4 py-2 text-xs first:border-t-0 dark:border-slate-800"
                  >
                    <a
                      href={fileUrl(job.id, file)}
                      target="_blank"
                      rel="noreferrer"
                      title={file}
                      className="truncate font-mono text-red-700 hover:underline dark:text-red-300"
                    >
                      {file}
                    </a>
                    <a
                      href={fileUrl(job.id, file, true)}
                      aria-label={`Download ${file}`}
                      title="Download"
                      className="shrink-0 rounded px-1.5 py-0.5 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
                    >
                      ↓
                    </a>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </div>

      {files.includes("visuals/manifest.json") && <VisualsGallery jobId={job.id} />}

      <JobLogs jobId={job.id} active={active} failed={job.status === "failed"} />

      <Link
        href="/jobs"
        className="inline-block text-sm text-red-700 hover:underline dark:text-red-300"
      >
        ← All jobs
      </Link>
    </div>
  );
}
