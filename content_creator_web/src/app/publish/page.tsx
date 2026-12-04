import Link from "next/link";
import { Suspense } from "react";
import PublishQueue from "@/components/PublishQueue";

export const metadata = { title: "Publish · Content Studio" };

export default function PublishPage() {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Publish</h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Send finished videos to your channels.
          </p>
        </div>
        <Link
          href="/publish/connections"
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
        >
          Connections
        </Link>
      </div>
      <Suspense fallback={<p className="text-sm text-slate-500">Loading videos…</p>}>
        <PublishQueue />
      </Suspense>
    </div>
  );
}
