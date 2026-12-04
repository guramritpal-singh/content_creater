import { getJobText } from "@/lib/api";
import { fileUrl } from "@/lib/files";

interface Entry {
  kind: "image" | "video" | null;
  file: string | null;
  provider: string;
  model: string | null;
  prompt: string | null;
  note: string | null;
}

/** What was made for each scene (visuals/manifest.json), with where it came from. */
export default async function VisualsGallery({ jobId }: { jobId: string }) {
  const text = await getJobText(jobId, "visuals/manifest.json");
  if (!text) return null;

  let scenes: Record<string, Entry>;
  try {
    scenes = (JSON.parse(text) as { scenes?: Record<string, Entry> }).scenes ?? {};
  } catch {
    return null;
  }
  const entries = Object.entries(scenes).sort(([a], [b]) => Number(a) - Number(b));
  if (entries.length === 0) return null;

  return (
    <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <h2 className="text-sm font-semibold">
        Scene visuals
        <span className="ml-2 text-xs font-normal text-slate-500 dark:text-slate-400">
          {entries.length}
        </span>
      </h2>
      <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {entries.map(([number, entry]) => {
          const src = entry.file ? fileUrl(jobId, `visuals/${entry.file}`) : null;
          return (
            <li key={number} className="space-y-1 text-xs">
              <div className="aspect-video overflow-hidden rounded-md bg-slate-100 dark:bg-slate-800">
                {src && entry.kind === "image" && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={src} alt={`Scene ${number}`} loading="lazy" className="size-full object-cover" />
                )}
                {src && entry.kind === "video" && (
                  <video src={src} muted loop controls preload="metadata" className="size-full object-cover" />
                )}
                {!src && (
                  <div className="flex size-full items-center justify-center text-slate-500">
                    plain background
                  </div>
                )}
              </div>
              <p className="font-medium">
                Scene {number} · {entry.provider}
                {entry.model && (
                  <span className="ml-1 font-mono font-normal text-slate-500">{entry.model}</span>
                )}
              </p>
              {entry.note && (
                <p className="text-amber-700 dark:text-amber-300">{entry.note}</p>
              )}
              {entry.prompt && (
                <details>
                  <summary className="cursor-pointer text-slate-500 dark:text-slate-400">
                    Prompt
                  </summary>
                  <p className="mt-1 text-slate-600 dark:text-slate-300">{entry.prompt}</p>
                </details>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
