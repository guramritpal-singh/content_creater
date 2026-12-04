import { decideJobAction } from "@/app/jobs/actions";
import { fileUrl } from "@/lib/files";
import type { Job } from "@/lib/api";

/** The voiceover is done and the job is paused: listen, then render the video or stop with audio. */
export default function AudioReviewPanel({ job }: { job: Job }) {
  const narration = (job.files ?? []).find((f) => f === "audio/narration.mp3");

  return (
    <section
      aria-label="Review the audio"
      className="space-y-4 rounded-lg border-2 border-amber-300 bg-white p-4 dark:border-amber-800 dark:bg-slate-900"
    >
      <div>
        <h2 className="font-semibold">Listen to the audio</h2>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          The voiceover is ready. Listen to it, then render the video, or finish now with just the
          audio. Rendering the video runs on this computer and uses no more voiceover credits.
        </p>
      </div>

      {narration ? (
        <audio
          controls
          preload="metadata"
          src={fileUrl(job.id, narration)}
          className="w-full"
          aria-label="Narration"
        />
      ) : (
        <p className="text-sm text-slate-500 dark:text-slate-400">
          The narration file is not available to play. Check Files.
        </p>
      )}

      <div className="flex flex-wrap gap-3">
        <form action={decideJobAction.bind(null, job.id, "approve")}>
          <button
            type="submit"
            className="rounded-md bg-green-600 px-4 py-2 text-sm font-medium text-white hover:bg-green-700"
          >
            Approve and render the video
          </button>
        </form>
        <form action={decideJobAction.bind(null, job.id, "finish")}>
          <button
            type="submit"
            className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
          >
            Finish with audio only
          </button>
        </form>
      </div>
    </section>
  );
}
