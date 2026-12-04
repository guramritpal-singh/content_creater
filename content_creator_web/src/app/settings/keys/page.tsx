import Link from "next/link";
import { Suspense } from "react";
import ApiKeysForm from "@/components/ApiKeysForm";
import { getCredentials } from "@/lib/api";

export const metadata = { title: "API keys · Content Studio" };

async function Loader() {
  const { view, error } = await getCredentials();
  if (error || !view) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error ?? "Could not load the keys."} Start the backend with{" "}
        <code className="font-mono">uv run serve</code>.
      </p>
    );
  }
  return (
    <section className="space-y-4 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
      <p className="text-sm text-slate-500 dark:text-slate-400">
        Keys saved here are encrypted in the database and loaded into the backend&apos;s memory when
        it starts. They are never shown again, and a key saved here wins over the same one in{" "}
        <code className="font-mono">.env</code>. Removing it brings the{" "}
        <code className="font-mono">.env</code> value back. The encryption key lives in a file next
        to the local database (<code className="font-mono">output/credentials.key</code>), so keep
        that file safe.
      </p>
      <ApiKeysForm view={view} />
    </section>
  );
}

export default function KeysPage() {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4">
      <div>
        <Link
          href="/settings"
          className="text-sm text-red-700 hover:underline dark:text-red-300"
        >
          ← Settings
        </Link>
        <h1 className="mt-1 text-2xl font-semibold">API keys</h1>
      </div>
      <Suspense fallback={<p className="text-sm text-slate-500">Loading keys…</p>}>
        <Loader />
      </Suspense>
    </div>
  );
}
