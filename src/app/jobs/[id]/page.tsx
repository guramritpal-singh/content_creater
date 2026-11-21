import { Suspense } from "react";
import JobDetail from "@/components/JobDetail";

export default function JobDetailPage({ params }: PageProps<"/jobs/[id]">) {
  return (
    <div className="mx-auto max-w-3xl">
      <Suspense
        fallback={<p className="text-sm text-slate-500 dark:text-slate-400">Loading job…</p>}
      >
        <JobDetail params={params} />
      </Suspense>
    </div>
  );
}
