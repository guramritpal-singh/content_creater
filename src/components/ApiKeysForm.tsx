"use client";

import { useActionState, useTransition } from "react";
import {
  deleteCredentialAction,
  saveCredentialAction,
  type SettingsState,
} from "@/app/settings/actions";
import type { CredentialRow, CredentialsView } from "@/lib/settings";

const SOURCE_LABEL = {
  database: "Saved here",
  env: "From the backend's .env",
} as const;

function KeyRow({ row }: { row: CredentialRow }) {
  const [state, action, saving] = useActionState<SettingsState, FormData>(
    saveCredentialAction.bind(null, row.name),
    { error: null, saved: false },
  );
  const [removing, startRemove] = useTransition();

  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-sm font-medium">{row.name}</span>
        <span
          className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
            row.set
              ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
              : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
          }`}
        >
          {row.source ? SOURCE_LABEL[row.source] : "Not set"}
        </span>
        <span className="text-xs text-slate-500 dark:text-slate-400">{row.purpose}</span>
      </div>

      {/* The key is write-only: it is never shown again after saving. */}
      <form
        action={action}
        key={`${row.source}-${state.saved}`}
        className="flex flex-wrap items-center gap-2"
      >
        <input
          name="value"
          type="password"
          autoComplete="off"
          spellCheck={false}
          placeholder={row.set ? "Paste a new key to replace it" : "Paste the key"}
          aria-label={`${row.name} value`}
          className="min-w-0 flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
        />
        <button
          type="submit"
          disabled={saving}
          className="rounded-md bg-red-600 px-3 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60"
        >
          {saving ? "Saving…" : "Save"}
        </button>
        {row.source === "database" && (
          <button
            type="button"
            disabled={removing}
            onClick={() =>
              startRemove(async () => {
                await deleteCredentialAction(row.name);
              })
            }
            className="rounded-md border border-slate-300 px-3 py-2 text-sm hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:hover:bg-slate-800"
          >
            Remove
          </button>
        )}
      </form>
      {state.error && (
        <p role="alert" className="text-xs text-red-600 dark:text-red-400">
          {state.error}
        </p>
      )}
    </li>
  );
}

/** Keys saved in the database (encrypted), loaded into the backend's memory when it starts. */
export default function ApiKeysForm({ view }: { view: CredentialsView }) {
  return (
    <div className="space-y-3">
      {!view.api_protected && (
        <p
          role="alert"
          className="rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950 dark:text-amber-200"
        >
          The backend has no <code className="font-mono">API_KEY</code>, so anyone who can reach it
          can replace or remove these keys. Set one in the backend&apos;s{" "}
          <code className="font-mono">.env</code> if it is reachable beyond this computer.
        </p>
      )}
      <ul className="max-w-3xl divide-y divide-slate-200 dark:divide-slate-800">
        {view.keys.map((row) => (
          <KeyRow key={row.name} row={row} />
        ))}
      </ul>
    </div>
  );
}
