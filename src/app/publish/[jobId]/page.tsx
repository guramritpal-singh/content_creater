import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import PublishForm from "@/components/PublishForm";
import { getPublishDetail } from "@/lib/api";

export const metadata = { title: "Publish a video · Content Studio" };

async function Loader({ params }: { params: Promise<{ jobId: string }> }) {
  const { jobId } = await params;
  const { data, error, notFound: missing } = await getPublishDetail(jobId);
  if (missing) notFound();
  if (error || !data) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error ?? "Could not load the video."}
      </p>
    );
  }
  return (
    <>
      <div>
        <Link href="/publish" className="text-sm text-red-700 hover:underline dark:text-red-300">
          ← Publish
        </Link>
        <h1 className="mt-1 text-2xl font-semibold">Publish “{data.topic}”</h1>
      </div>
      <PublishForm detail={data} />
    </>
  );
}

export default function PublishVideoPage({ params }: { params: Promise<{ jobId: string }> }) {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-6">
      <Suspense fallback={<p className="text-sm text-slate-500">Loading…</p>}>
        <Loader params={params} />
      </Suspense>
    </div>
  );
}
