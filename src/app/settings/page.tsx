import { Suspense } from "react";
import VisualsSettingsForm from "@/components/VisualsSettingsForm";
import { getSettings } from "@/lib/api";
import { describeVisuals } from "@/lib/settings";

export const metadata = { title: "Settings · Content Studio" };

async function Loader() {
  const { view, error } = await getSettings();
  if (error || !view) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error ?? "Could not load the settings."} Start the backend with{" "}
        <code className="font-mono">uv run serve</code>.
      </p>
    );
  }
  return (
    <div className="space-y-6">
      {view.error && (
        <div
          role="alert"
          className="rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
        >
          <p className="font-medium">There is a mistake in {view.config_file}.</p>
          <p className="mt-1 font-mono text-xs break-words">{view.error}</p>
        </div>
      )}
      <section className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
        <div>
          <h2 className="font-semibold">Visuals</h2>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Currently: <strong>{describeVisuals(view.visuals)}</strong>. This is what the video
            shows behind the narration. Values saved here are kept in the database and win over{" "}
            <code className="font-mono">{view.config_file}</code>, which is left as it is. API keys
            stay in the backend&apos;s <code className="font-mono">.env</code>.
          </p>
        </div>
        <VisualsSettingsForm view={view} />
      </section>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <div className="mx-auto max-w-4xl space-y-4">
      <h1 className="text-2xl font-semibold">Settings</h1>
      <Suspense fallback={<p className="text-sm text-slate-500">Loading settings…</p>}>
        <Loader />
      </Suspense>
    </div>
  );
}
