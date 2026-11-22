import Link from "next/link";
import { Suspense } from "react";
import ApiKeysForm from "@/components/ApiKeysForm";
import { getConnectors } from "@/lib/api";

export const metadata = { title: "Connectors · Content Studio" };

async function Loader() {
  const { data, error } = await getConnectors();
  if (error || !data) {
    return (
      <p role="alert" className="text-sm text-amber-700 dark:text-amber-300">
        {error ?? "Could not load the connectors."} Start the backend with{" "}
        <code className="font-mono">uv run serve</code>.
      </p>
    );
  }

  return (
    <ul className="max-w-4xl space-y-4">
      {data.map((c) => (
        <li
          key={c.name}
          className={`space-y-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 ${
            c.available ? "" : "opacity-70"
          }`}
        >
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="font-semibold">{c.label}</h2>
            {!c.available && (
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-500 dark:bg-slate-800">
                Coming soon
              </span>
            )}
            <span className="text-sm text-slate-500 dark:text-slate-400">{c.note}</span>
          </div>

          {c.available && (
            <>
              <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-600 dark:text-slate-300">
                <li>
                  In the{" "}
                  {c.setup_url ? (
                    <a
                      href={c.setup_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-red-700 hover:underline dark:text-red-300"
                    >
                      Google Cloud console
                    </a>
                  ) : (
                    "platform console"
                  )}
                  , create a project and turn on the <strong>YouTube Data API v3</strong>.
                </li>
                <li>
                  Set up the OAuth consent screen, and add your own Google account as a test user.
                </li>
                <li>
                  Create credentials: <strong>OAuth client ID</strong>, type{" "}
                  <strong>Web application</strong>.
                </li>
                <li>
                  Under <strong>Authorized redirect URIs</strong>, add exactly this address:
                  <input
                    readOnly
                    value={c.redirect_uri}
                    aria-label="Redirect URI"
                    className="mt-1 block w-full rounded-md border border-slate-300 bg-slate-50 px-3 py-1.5 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                  />
                </li>
                <li>Paste the client ID and client secret below, then connect on the Publish page.</li>
              </ol>
              <ApiKeysForm view={{ keys: c.fields, api_protected: true }} />
              <p className="text-xs text-slate-500 dark:text-slate-400">
                The values are write-only and stored encrypted, like the API keys. The redirect
                address uses <code className="font-mono">PUBLIC_API_URL</code> from the backend&apos;s{" "}
                <code className="font-mono">.env</code> (default{" "}
                <code className="font-mono">http://localhost:8000</code>). While the Google app is
                in testing mode, Google may expire the connection after about a week, and videos
                from an unverified app may be limited to private. Check Google&apos;s current rules.
              </p>
              <Link
                href="/publish/connections"
                className="inline-block text-sm text-red-700 hover:underline dark:text-red-300"
              >
                Go to Publish, Connections →
              </Link>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

export default function ConnectorsPage() {
  return (
    <div className="mx-auto w-full max-w-[1500px] space-y-4">
      <div>
        <Link href="/settings" className="text-sm text-red-700 hover:underline dark:text-red-300">
          ← Settings
        </Link>
        <h1 className="mt-1 text-2xl font-semibold">Connectors</h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          The app&apos;s sign-in details for each publishing platform.
        </p>
      </div>
      <Suspense fallback={<p className="text-sm text-slate-500">Loading…</p>}>
        <Loader />
      </Suspense>
    </div>
  );
}
