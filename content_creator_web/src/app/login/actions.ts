"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { API_BASE_URL, serviceHeaders } from "@/lib/api";
import { SESSION_COOKIE, safeNext } from "@/lib/session";

export interface LoginState {
  error: string | null;
}

export async function loginAction(_: LoginState, form: FormData): Promise<LoginState> {
  const username = String(form.get("username") ?? "");
  const password = String(form.get("password") ?? "");
  if (!username.trim() || !password) return { error: "Enter your user name and password." };

  let token: string;
  let seconds: number;
  try {
    const res = await fetch(`${API_BASE_URL}/auth/login`, {
      method: "POST",
      headers: serviceHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ username, password }),
      cache: "no-store",
      signal: AbortSignal.timeout(10_000),
    });
    if (res.status === 404) return { error: "The API has no logon yet. Restart the backend (uv run serve)." };
    if (!res.ok) {
      const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      return { error: typeof body?.detail === "string" ? body.detail : `API returned ${res.status}` };
    }
    ({ token, expires_in: seconds } = (await res.json()) as { token: string; expires_in: number });
  } catch {
    return { error: `Cannot reach the API at ${API_BASE_URL}` };
  }

  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production" && process.env.COOKIE_SECURE !== "false",
    path: "/",
    maxAge: seconds,
  });
  redirect(safeNext(form.get("next")));
}

export async function logoutAction(): Promise<void> {
  (await cookies()).delete(SESSION_COOKIE);
  redirect("/login");
}
