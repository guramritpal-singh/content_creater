import { cookies } from "next/headers";
import { SESSION_COOKIE } from "@/lib/session-cookie";
import type { Brief, ChatMessage, ChatResult } from "@/lib/brief";
import type { PipelineOverview } from "@/lib/pipeline";

export type JobStatus =
  | "queued"
  | "running"
  | "awaiting_approval"
  | "completed"
  | "failed"
  | "rejected"
  | "cancelled";

export type StepStatus = "pending" | "running" | "done" | "skipped" | "failed";

export interface Step {
  key: string;
  label: string;
  status: StepStatus;
  detail: string | null;
  attempts: number;
}

export interface JobRequest {
  topic: string;
  audience: string;
  duration_minutes: number;
  /** Specifics (tone, points to cover, things to avoid). Missing on older jobs. */
  notes?: string;
  voiceover: boolean;
  make_video: boolean;
  require_approval: boolean;
  /** Pause after the voiceover so you can listen first. Missing on older jobs. */
  require_video_approval?: boolean;
  visuals?: "default" | "plain" | "stock" | "own" | "ai_image" | "ai_video";
  /** The job's own AI model; null or missing means the one in the pipeline settings. */
  visuals_model?: string | null;
  /** The planning chat the job was created from (only for jobs made through the chat). */
  conversation?: { role: "user" | "assistant"; content: string }[];
}

export interface Job {
  id: string;
  status: JobStatus;
  request: JobRequest;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
  /** While awaiting approval: "review" (the draft) or "audio_review" (the audio, before the video). */
  awaiting_step?: string | null;
  resume_count?: number;
  /** Only on the detail response: a stop was asked for and the job is finishing its current step. */
  stopping?: boolean;
  /** Only on the detail response: true for failed or stopped jobs. */
  resumable?: boolean;
  /** Key of the step a resume would continue from. */
  resume_from?: string | null;
  steps?: Step[];
  files?: string[];
}

export const API_BASE_URL = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";

/** Server-side only: the API key (when one is set) for calls that are made before anyone has signed in. */
export function serviceHeaders(extra: Record<string, string> = {}): Record<string, string> {
  return process.env.API_KEY ? { "X-API-Key": process.env.API_KEY, ...extra } : extra;
}

/** Server-side only: the key, and the signed-in user's token, which the API needs on every call. */
export async function apiHeaders(extra: Record<string, string> = {}): Promise<Record<string, string>> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  return serviceHeaders(token ? { Authorization: `Bearer ${token}`, ...extra } : extra);
}

export async function getJobs(): Promise<{ jobs: Job[]; error: string | null }> {
  try {
    const res = await fetch(`${API_BASE_URL}/jobs`, {
      headers: await apiHeaders(),
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (!res.ok) {
      return { jobs: [], error: `API returned ${res.status}` };
    }
    return { jobs: (await res.json()) as Job[], error: null };
  } catch {
    return { jobs: [], error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

export async function getJob(
  id: string,
): Promise<{ job: Job | null; error: string | null }> {
  try {
    const res = await fetch(`${API_BASE_URL}/jobs/${encodeURIComponent(id)}`, {
      headers: await apiHeaders(),
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (res.status === 404) return { job: null, error: null };
    if (!res.ok) return { job: null, error: `API returned ${res.status}` };
    return { job: (await res.json()) as Job, error: null };
  } catch {
    return { job: null, error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

export async function getPipeline(): Promise<{ pipeline: PipelineOverview | null; error: string | null }> {
  try {
    const res = await fetch(`${API_BASE_URL}/pipeline`, {
      headers: await apiHeaders(),
      cache: "no-store",
      signal: AbortSignal.timeout(10_000),
    });
    if (res.status === 404) {
      return {
        pipeline: null,
        error:
          "This version of the API doesn't have the pipeline overview yet. Restart the backend (uv run serve) to load the latest version",
      };
    }
    if (!res.ok) return { pipeline: null, error: `API returned ${res.status}` };
    return { pipeline: (await res.json()) as PipelineOverview, error: null };
  } catch {
    return { pipeline: null, error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

/** One turn of the brief conversation. The whole chat and current brief are sent each time. */
export async function chatBrief(messages: ChatMessage[], brief: Brief): Promise<ChatResult> {
  try {
    const res = await fetch(`${API_BASE_URL}/brief/chat`, {
      method: "POST",
      headers: await apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify({ messages, brief }),
      cache: "no-store",
      signal: AbortSignal.timeout(120_000),
    });
    if (res.status === 404) {
      // An older backend that predates the chat feature has no /brief/chat route.
      return {
        ok: false,
        error:
          "The API doesn't have the chat feature yet. Restart the backend (uv run serve) to load the latest version, or use the plain form below.",
      };
    }
    if (!res.ok) {
      let detail = `API returned ${res.status}`;
      try {
        const body = (await res.json()) as { detail?: unknown };
        if (typeof body.detail === "string") detail = body.detail;
        else if (res.status === 422) detail = "That message could not be sent (too long?).";
      } catch {
        /* keep the status-based message */
      }
      return { ok: false, error: detail };
    }
    const data = (await res.json()) as { reply: string; brief: Brief; ready: boolean };
    return { ok: true, reply: data.reply, brief: data.brief, ready: data.ready };
  } catch {
    return { ok: false, error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

/** Reads a text output file (script, storyboard, package) of a job. */
export async function getJobText(id: string, path: string): Promise<string | null> {
  try {
    const url = `${API_BASE_URL}/jobs/${encodeURIComponent(id)}/files/${path
      .split("/")
      .map(encodeURIComponent)
      .join("/")}`;
    const res = await fetch(url, {
      headers: await apiHeaders(),
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    return res.ok ? await res.text() : null;
  } catch {
    return null;
  }
}

/**
 * Approve or reject a draft, finish with audio only, or resume a failed job.
 * Returns an error message, or null on success.
 */
export async function decideJob(
  id: string,
  decision: "approve" | "reject" | "finish" | "resume" | "stop",
): Promise<string | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/jobs/${encodeURIComponent(id)}/${decision}`, {
      method: "POST",
      headers: await apiHeaders(),
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    if (res.status === 409) return "This job's status changed, so that action no longer applies.";
    return res.ok ? null : `API returned ${res.status}`;
  } catch {
    return `Cannot reach the API at ${API_BASE_URL}`;
  }
}

export async function createJob(
  request: JobRequest,
): Promise<{ job: Job | null; error: string | null }> {
  try {
    const res = await fetch(`${API_BASE_URL}/jobs`, {
      method: "POST",
      headers: await apiHeaders({ "Content-Type": "application/json" }),
      body: JSON.stringify(request),
      cache: "no-store",
      signal: AbortSignal.timeout(10000),
    });
    if (!res.ok) {
      return { job: null, error: `API returned ${res.status}` };
    }
    return { job: (await res.json()) as Job, error: null };
  } catch {
    return { job: null, error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

// ---- Settings: visuals overrides saved in the database ------------------------------------

type SettingsResult = { view: import("@/lib/settings").SettingsView | null; error: string | null };

async function settingsCall(method: "GET" | "PUT" | "DELETE", body?: unknown): Promise<SettingsResult> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/settings/pipeline${method === "GET" ? "" : "/visuals"}`,
      {
        method,
        headers: await apiHeaders(body ? { "Content-Type": "application/json" } : {}),
        body: body ? JSON.stringify(body) : undefined,
        cache: "no-store",
        signal: AbortSignal.timeout(10_000),
      },
    );
    if (res.status === 404) {
      return {
        view: null,
        error: "This version of the API has no settings endpoints. Restart the backend (uv run serve).",
      };
    }
    if (res.status === 422) {
      const data = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      return {
        view: null,
        error: typeof data?.detail === "string" ? data.detail : "Those values are not valid.",
      };
    }
    if (!res.ok) return { view: null, error: `API returned ${res.status}` };
    return { view: (await res.json()) as SettingsResult["view"], error: null };
  } catch {
    return { view: null, error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

export const getSettings = () => settingsCall("GET");
export const saveVisualsSettings = (values: unknown) => settingsCall("PUT", values);
export const resetVisualsSettings = () => settingsCall("DELETE");

// ---- API keys saved in the database (values are write-only: they are never returned) -------

type CredentialsResult = {
  view: import("@/lib/settings").CredentialsView | null;
  error: string | null;
};

async function credentialsCall(
  method: "GET" | "PUT" | "DELETE",
  name?: string,
  value?: string,
): Promise<CredentialsResult> {
  try {
    const res = await fetch(
      `${API_BASE_URL}/settings/credentials${name ? `/${encodeURIComponent(name)}` : ""}`,
      {
        method,
        headers: await apiHeaders(value !== undefined ? { "Content-Type": "application/json" } : {}),
        body: value !== undefined ? JSON.stringify({ value }) : undefined,
        cache: "no-store",
        signal: AbortSignal.timeout(10_000),
      },
    );
    if (res.status === 404) {
      return { view: null, error: "This version of the API has no key settings. Restart the backend (uv run serve)." };
    }
    if (res.status === 422) {
      const data = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      return { view: null, error: typeof data?.detail === "string" ? data.detail : "That key is not valid." };
    }
    if (!res.ok) return { view: null, error: `API returned ${res.status}` };
    return { view: (await res.json()) as CredentialsResult["view"], error: null };
  } catch {
    return { view: null, error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

export const getCredentials = () => credentialsCall("GET");
export const saveCredential = (name: string, value: string) => credentialsCall("PUT", name, value);
export const deleteCredential = (name: string) => credentialsCall("DELETE", name);

// ---- Saved planning chats -------------------------------------------------------------------

import type { ChatSummary, SavedChat } from "@/lib/chats";

async function chatsFetch(path: string, init?: RequestInit): Promise<Response | null> {
  try {
    return await fetch(`${API_BASE_URL}/chats${path}`, {
      ...init,
      headers: await apiHeaders(init?.body ? { "Content-Type": "application/json" } : {}),
      cache: "no-store",
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    return null;
  }
}

export async function listSavedChats(): Promise<ChatSummary[]> {
  const res = await chatsFetch("");
  return res?.ok ? ((await res.json()) as ChatSummary[]) : [];
}

export async function getSavedChat(id: string): Promise<SavedChat | null> {
  const res = await chatsFetch(`/${encodeURIComponent(id)}`);
  return res?.ok ? ((await res.json()) as SavedChat) : null;
}

/** Creates the chat when `id` is null, otherwise updates it. Null if the API could not save it. */
export async function saveChat(
  id: string | null,
  body: { messages: ChatMessage[]; brief: Brief; ready: boolean; job_id?: string },
): Promise<SavedChat | null> {
  const res = await chatsFetch(id ? `/${encodeURIComponent(id)}` : "", {
    method: id ? "PUT" : "POST",
    body: JSON.stringify(body),
  });
  if (res?.status === 404 && id) return saveChat(null, body); // it was deleted elsewhere: start it again
  return res?.ok ? ((await res.json()) as SavedChat) : null;
}

export async function deleteSavedChat(id: string): Promise<void> {
  await chatsFetch(`/${encodeURIComponent(id)}`, { method: "DELETE" });
}

// ---- Publish ---------------------------------------------------------------------------------

import type {
  Connector,
  PlatformStatus,
  PublicationSummary,
  PublishDetail,
  PublishOverview,
} from "@/lib/publish";

async function publishCall<T>(
  method: "GET" | "POST" | "DELETE",
  path: string,
  body?: unknown,
): Promise<{ data: T | null; error: string | null; notFound?: boolean }> {
  try {
    const res = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers: await apiHeaders(body !== undefined ? { "Content-Type": "application/json" } : {}),
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: "no-store",
      signal: AbortSignal.timeout(15_000),
    });
    if (res.status === 404) return { data: null, error: "Not found", notFound: true };
    if (!res.ok) {
      const detail = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      return {
        data: null,
        error: typeof detail?.detail === "string" ? detail.detail : `API returned ${res.status}`,
      };
    }
    return { data: (await res.json().catch(() => ({}))) as T, error: null };
  } catch {
    return { data: null, error: `Cannot reach the API at ${API_BASE_URL}` };
  }
}

export const getPublishOverview = () => publishCall<PublishOverview>("GET", "/publish");
export const getPublishDetail = (jobId: string) =>
  publishCall<PublishDetail>("GET", `/publish/jobs/${encodeURIComponent(jobId)}`);
export const getPlatforms = () => publishCall<PlatformStatus[]>("GET", "/publish/platforms");
export const createPublications = (jobId: string, body: unknown) =>
  publishCall<PublicationSummary[]>("POST", `/publish/jobs/${encodeURIComponent(jobId)}`, body);
export const retryPublication = (id: string) =>
  publishCall<PublicationSummary>("POST", `/publish/publications/${encodeURIComponent(id)}/retry`);
export const startConnect = (name: string, returnTo: string) =>
  publishCall<{ url: string }>(
    "POST",
    `/publish/platforms/${encodeURIComponent(name)}/connect?return_to=${encodeURIComponent(returnTo)}`,
  );
export const disconnectPlatform = (name: string) =>
  publishCall<unknown>("DELETE", `/publish/platforms/${encodeURIComponent(name)}/connection`);
export const getConnectors = () => publishCall<Connector[]>("GET", "/settings/connectors");
