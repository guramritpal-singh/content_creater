import Link from "next/link";
import { Suspense } from "react";
import {
  connectPlatformAction,
  disconnectPlatformAction,
} from "@/app/publish/actions";
import { getPlatforms } from "@/lib/api";

export const metadata = { title: "Connections · Content Studio" };

async function Loader({
  searchParams,
}: {
  searchParams: Promise<{ connected?: string; error?: string }>;
}) {
  const { connected, error: problem } = await searchParams;
  const { data, error } = await getPlatforms();
  if (error || !data) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error ?? "Could not load the platforms."}
      </p>
    );
  }
  const label = data.find((p) => p.name === connected)?.label;

  return (
    <>
      {connected && label && (
        <p
          role="status"
          className="rounded-md border border-green-300 bg-green-50 px-4 py-2 text-sm text-green-800 dark:border-green-800 dark:bg-green-950 dark:text-green-200"
        >
          {label} is connected.
        </p>
      )}
      {problem && (
        <p
          role="alert"
          className="rounded-md border border-red-300 bg-red-50 px-4 py-2 text-sm text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
        >
          {problem}
        </p>
      )}

      <ul className="max-w-3xl space-y-3">
        {data.map((p) => (
          <li
            key={p.name}
            className={`flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 ${
              p.available ? "" : "opacity-70"
            }`}
          >
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                {p.label}
                {!p.available && (
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-normal text-slate-500 dark:bg-slate-800">
                    Coming soon
                  </span>
                )}
                {p.connected && (
                  <span className="rounded bg-green-100 px-1.5 py-0.5 text-[11px] font-medium text-green-700 dark:bg-green-950 dark:text-green-300">
                    Connected
                  </span>
                )}
              </p>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                {p.connected
                  ? `${p.account} · can upload videos`
                  : (p.problem ?? p.note)}
              </p>
            </div>

            {p.available && p.connected && (
              <form action={disconnectPlatformAction.bind(null, p.name)}>
                <button className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800">
                  Disconnect
                </button>
              </form>
            )}
            {p.available && !p.connected && p.configured && (
              <form action={connectPlatformAction.bind(null, p.name)}>
                <button className="rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-700">
                  Connect {p.label}
                </button>
              </form>
            )}
            {p.available && !p.configured && (
              <Link
                href="/settings/connectors"
                className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                Set up first
              </Link>
            )}
          </li>
        ))}
      </ul>
      <p className="max-w-3xl text-xs text-slate-500 dark:text-slate-400">
        Signing in happens on the platform&apos;s own page. Passwords are never entered here, and
        the access this app receives is stored encrypted.
      </p>
    </>
  );
}

export default function ConnectionsPage({
  searchParams,
}: {
  searchParams: Promise<{ connected?: string; error?: string }>;
}) {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4">
      <div>
        <Link href="/publish" className="text-sm text-red-700 hover:underline dark:text-red-300">
          ← Publish
        </Link>
        <h1 className="mt-1 text-2xl font-semibold">Connections</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Accounts this app can publish to.
        </p>
      </div>
      <Suspense fallback={<p className="text-sm text-slate-500">Loading…</p>}>
        <Loader searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
