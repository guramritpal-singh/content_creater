import { Suspense } from "react";
import PipelineMap from "@/components/PipelineMap";
import { getPipeline } from "@/lib/api";

export const metadata = { title: "Pipeline · Content Studio" };

async function PipelineLoader() {
  const { pipeline, error } = await getPipeline();
  if (error || !pipeline) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error ?? "Could not load the pipeline."}. Start the backend with{" "}
        <code className="font-mono">uv run serve</code>.
      </p>
    );
  }
  return (
    <div className="space-y-6">
      {pipeline.settings_error && (
        <div
          role="alert"
          className="rounded-md border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
        >
          <p className="font-medium">There is a mistake in the pipeline settings file.</p>
          <p className="mt-1 font-mono text-xs break-words">{pipeline.settings_error}</p>
          <p className="mt-1 text-xs">
            This page shows the defaults until it is fixed, and jobs will fail at the voiceover or
            video step. Fix the file, then resume the job.
          </p>
        </div>
      )}
      <PipelineMap overview={pipeline} />
    </div>
  );
}

export default function PipelinePage() {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Pipeline</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          How work flows from your brief to the finished video: the agents, what each one is asked
          to do, and the steps in between. Click any step to see its details.
        </p>
      </div>
      <Suspense
        fallback={<p className="text-sm text-slate-500 dark:text-slate-400">Loading pipeline…</p>}
      >
        <PipelineLoader />
      </Suspense>
    </div>
  );
}
