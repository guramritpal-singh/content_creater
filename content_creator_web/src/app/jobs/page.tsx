import { Suspense } from "react";
import BriefChat from "@/components/BriefChat";
import JobsList from "@/components/JobsList";
import NewJobForm from "@/components/NewJobForm";
import { getSettings, listSavedChats } from "@/lib/api";
import { describeVisuals } from "@/lib/settings";

/** The forms, told what "Pipeline default" currently means. */
async function Forms() {
  const [{ view }, chats] = await Promise.all([getSettings(), listSavedChats()]);
  const label = view ? describeVisuals(view.visuals) : undefined;
  return (
    <>
      <BriefChat defaultLabel={label} initialChats={chats} visualsSettings={view?.visuals} />

      <details className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
        <summary className="cursor-pointer px-4 py-3 text-sm font-medium">
          Prefer a plain form?
        </summary>
        <div className="border-t border-slate-200 p-4 dark:border-slate-800">
          <NewJobForm defaultLabel={label} visualsSettings={view?.visuals} />
        </div>
      </details>
    </>
  );
}

export default function JobsPage() {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Jobs</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Plan a new video by chatting, then create the job and track its progress.
        </p>
      </div>

      <Suspense
        fallback={<p className="text-sm text-slate-500 dark:text-slate-400">Loading…</p>}
      >
        <Forms />
      </Suspense>

      <Suspense
        fallback={<p className="text-sm text-slate-500 dark:text-slate-400">Loading jobs…</p>}
      >
        <JobsList />
      </Suspense>
    </div>
  );
}
