import { API_BASE_URL, serviceHeaders } from "@/lib/api";

export { SESSION_COOKIE } from "@/lib/session-cookie";

/** True when the backend accepts this token. Any failure (even an unreachable backend) means not signed in. */
export async function isSignedIn(token: string | undefined): Promise<boolean> {
  if (!token) return false;
  try {
    const res = await fetch(`${API_BASE_URL}/auth/me`, {
      headers: serviceHeaders({ Authorization: `Bearer ${token}` }),
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    return res.ok;
  } catch {
    return false;
  }
}

/** Only a path inside this site is a safe place to send someone after they sign in. */
export function safeNext(value: FormDataEntryValue | string | null | undefined): string {
  return typeof value === "string" && value.startsWith("/") && !value.startsWith("//") && !value.startsWith("/\\")
    ? value
    : "/";
}
