import Link from "next/link";
import AutoRefresh from "@/components/AutoRefresh";
import { retryPublicationAction } from "@/app/publish/actions";
import { formatDate } from "@/components/JobsList";
import { getPublishOverview } from "@/lib/api";
import {
  describePublication,
  megabytes,
  type PublicationSummary,
  type PublishableVideo,
} from "@/lib/publish";

const PILL: Record<PublicationSummary["status"], string> = {
  queued: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  uploading: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300",
  published: "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300",
  failed: "bg-red-100 text-red-700 dark:bg-red-950 dark:text-red-300",
};

function Row({ video, labels }: { video: PublishableVideo; labels: Map<string, string> }) {
  // The newest attempt per platform is what counts.
  const latest = new Map<string, PublicationSummary>();
  for (const p of [...video.publications].reverse()) latest.set(p.platform, p);
  const attempts = [...latest.values()];
  const failed = attempts.filter((p) => p.status === "failed");

  return (
    <li className="grid gap-3 border-t border-slate-200 px-4 py-3 first:border-t-0 sm:grid-cols-[minmax(0,1.4fr)_minmax(0,1.6fr)_auto] sm:items-center dark:border-slate-800">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{video.title}</p>
        <p className="text-xs text-slate-500 dark:text-slate-400">
          <Link href={`/jobs/${video.job_id}`} className="font-mono hover:underline">
            {video.job_id}
          </Link>{" "}
          · {megabytes(video.size_bytes)} · {formatDate(video.created_at)} UTC
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {attempts.length === 0 ? (
          <span className="text-xs text-slate-500 dark:text-slate-400">Not published yet</span>
        ) : (
          attempts.map((p) => (
            <span
              key={p.id}
              className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${PILL[p.status]}`}
            >
              {describePublication(p, labels.get(p.platform) ?? p.platform)}
            </span>
          ))
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 sm:justify-end">
        {attempts
          .filter((p) => p.status === "published" && p.external_url)
          .map((p) => (
            <a
              key={p.id}
              href={p.external_url!}
              target="_blank"
              rel="noreferrer"
              className="text-sm text-red-700 hover:underline dark:text-red-300"
            >
              View ↗
            </a>
          ))}
        {failed.map((p) => (
          <form key={p.id} action={retryPublicationAction.bind(null, p.id)}>
            <button className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800">
              Retry
            </button>
          </form>
        ))}
        <Link
          href={`/publish/${video.job_id}`}
          className="rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700"
        >
          Publish…
        </Link>
      </div>

      {failed.map((p) => (
        <p
          key={p.id}
          role="alert"
          className="text-xs text-red-700 sm:col-span-3 dark:text-red-300"
        >
          {labels.get(p.platform) ?? p.platform}: {p.error}
        </p>
      ))}
    </li>
  );
}

/** Finished videos and where each has been published. Refreshes itself while an upload runs. */
export default async function PublishQueue() {
  const { data, error } = await getPublishOverview();
  if (error || !data) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error ?? "Could not load the videos."} Start the backend with{" "}
        <code className="font-mono">uv run serve</code>.
      </p>
    );
  }
  const labels = new Map(data.platforms.map((p) => [p.name, p.label]));
  const sending = data.videos.some((v) =>
    v.publications.some((p) => p.status === "queued" || p.status === "uploading"),
  );

  return (
    <>
      <AutoRefresh active={sending} intervalMs={3000} />
      {data.videos.length === 0 ? (
        <div className="rounded-lg border border-dashed border-slate-300 p-8 text-center text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400">
          <p className="font-medium text-slate-700 dark:text-slate-200">No finished videos yet</p>
          <p className="mt-1">A video shows up here when a job completes with its video.</p>
          <Link href="/jobs" className="mt-3 inline-block text-red-700 hover:underline dark:text-red-300">
            Start a job
          </Link>
        </div>
      ) : (
        <ul className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          {data.videos.map((v) => (
            <Row key={v.job_id} video={v} labels={labels} />
          ))}
        </ul>
      )}
    </>
  );
}
