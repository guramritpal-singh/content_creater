import { decideJobAction } from "@/app/jobs/actions";
import { getJobText, type Job } from "@/lib/api";

interface Scene {
  number: number;
  narration: string;
  on_screen_text: string;
  visual_direction: string;
  footage_keywords: string[];
  duration_seconds: number;
}

function parseScenes(json: string | null): Scene[] {
  if (!json) return [];
  try {
    return (JSON.parse(json) as { scenes: Scene[] }).scenes ?? [];
  } catch {
    return [];
  }
}

function TextBlock({ title, text, open = false }: { title: string; text: string | null; open?: boolean }) {
  return (
    <details open={open} className="rounded-md border border-slate-200 dark:border-slate-700">
      <summary className="cursor-pointer px-3 py-2 text-sm font-medium">{title}</summary>
      <pre className="max-h-96 overflow-auto border-t border-slate-200 p-3 text-sm whitespace-pre-wrap dark:border-slate-700">
        {text ?? "Not available."}
      </pre>
    </details>
  );
}

/** Draft review: shows what was generated and asks for approval before paid steps run. */
export default async function ReviewPanel({ job }: { job: Job }) {
  const [script, pkg, storyboard] = await Promise.all([
    getJobText(job.id, "script.md"),
    getJobText(job.id, "youtube_package.md"),
    getJobText(job.id, "storyboard.json"),
  ]);
  const scenes = parseScenes(storyboard);
  const listensFirst =
    job.request.require_video_approval && job.request.voiceover && job.request.make_video;
  const next = listensFirst
    ? "voiceover (you'll get to listen before the video is rendered)"
    : [job.request.voiceover && "voiceover", job.request.make_video && "video"]
        .filter(Boolean)
        .join(" and ");

  return (
    <section
      aria-label="Review draft"
      className="space-y-4 rounded-lg border-2 border-amber-300 bg-white p-4 dark:border-amber-800 dark:bg-slate-900"
    >
      <div>
        <h2 className="font-semibold">Review the draft</h2>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Approving starts the {next}. Rejecting stops here and spends nothing more.
        </p>
      </div>

      <TextBlock title="Script" text={script} open />
      <TextBlock title="YouTube title, description and tags" text={pkg} />

      <details className="rounded-md border border-slate-200 dark:border-slate-700">
        <summary className="cursor-pointer px-3 py-2 text-sm font-medium">
          Storyboard ({scenes.length} scenes)
        </summary>
        <ol className="divide-y divide-slate-100 border-t border-slate-200 dark:divide-slate-800 dark:border-slate-700">
          {scenes.map((scene) => (
            <li key={scene.number} className="space-y-1 p-3 text-sm">
              <div className="font-medium">
                Scene {scene.number}{" "}
                <span className="font-normal text-slate-500">· ~{scene.duration_seconds}s</span>
              </div>
              {scene.on_screen_text && <div>On screen: “{scene.on_screen_text}”</div>}
              <div className="text-slate-600 dark:text-slate-300">{scene.visual_direction}</div>
              {scene.footage_keywords.length > 0 && (
                <div className="text-xs text-slate-500">
                  Footage: {scene.footage_keywords.join(", ")}
                </div>
              )}
            </li>
          ))}
        </ol>
      </details>

      <div className="flex gap-3">
        <form action={decideJobAction.bind(null, job.id, "approve")}>
          <button
            type="submit"
            className="rounded-md bg-green-600 px-4 py-2 text-sm font-medium text-white hover:bg-green-700"
          >
            Approve and continue
          </button>
        </form>
        <form action={decideJobAction.bind(null, job.id, "reject")}>
          <button
            type="submit"
            className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
          >
            Reject
          </button>
        </form>
      </div>
    </section>
  );
}
