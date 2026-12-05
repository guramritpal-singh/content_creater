"use client";

import { useActionState } from "react";
import { loginAction, type LoginState } from "@/app/login/actions";

const FIELD =
  "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950";

export default function LoginForm({ next }: { next: string }) {
  const [state, action, signingIn] = useActionState<LoginState, FormData>(loginAction, { error: null });

  return (
    <form action={action} className="flex flex-col gap-4">
      <input type="hidden" name="next" value={next} />
      <label className="flex flex-col gap-1 text-sm font-medium">
        User name
        <input name="username" autoComplete="username" autoFocus required className={FIELD} />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        Password
        <input name="password" type="password" autoComplete="current-password" required className={FIELD} />
      </label>
      {state.error && (
        <p role="alert" className="text-sm text-red-600 dark:text-red-400">
          {state.error}
        </p>
      )}
      <button
        type="submit"
        disabled={signingIn}
        className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60"
      >
        {signingIn ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
