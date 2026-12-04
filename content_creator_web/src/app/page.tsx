import { Suspense } from "react";
import DashboardData from "@/components/DashboardData";

export default function DashboardPage() {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-6">
      <div>
        <h1 className="text-2xl font-semibold">Dashboard</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Overview of your video generation jobs.
        </p>
      </div>
      <Suspense
        fallback={
          <p className="text-sm text-slate-500 dark:text-slate-400">Loading jobs…</p>
        }
      >
        <DashboardData />
      </Suspense>
    </div>
  );
}
