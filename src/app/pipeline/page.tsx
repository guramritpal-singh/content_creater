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
  return <PipelineMap overview={pipeline} />;
}

export default function PipelinePage() {
  return (
    <div className="mx-auto max-w-6xl space-y-6">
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
