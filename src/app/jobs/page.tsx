import { Suspense } from "react";
import JobsList from "@/components/JobsList";
import NewJobForm from "@/components/NewJobForm";

export default function JobsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Jobs</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Start a new video and track its progress.
        </p>
      </div>
      <NewJobForm />
      <Suspense
        fallback={<p className="text-sm text-slate-500 dark:text-slate-400">Loading jobs…</p>}
      >
        <JobsList />
      </Suspense>
    </div>
  );
}
