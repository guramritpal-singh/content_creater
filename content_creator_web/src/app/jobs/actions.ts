"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { createJob, decideJob, getJob } from "@/lib/api";
import { MODEL_NAME } from "@/lib/models";

export interface FormState {
  error: string | null;
  /** Set by the chat form when the job was created, so it can reset itself and open the job. */
  jobId?: string;
}

const VISUALS = ["default", "plain", "stock", "own", "ai_image", "ai_video"] as const;

function parseVisuals(value: FormDataEntryValue | null) {
  return VISUALS.find((v) => v === value) ?? "default";
}

type Conversation = { role: "user" | "assistant"; content: string }[];

function parseConversation(value: FormDataEntryValue | null): Conversation {
  try {
    const data = JSON.parse(String(value ?? "[]")) as unknown;
    if (!Array.isArray(data)) return [];
    return data
      .filter(
        (m): m is { role: "user" | "assistant"; content: string } =>
          (m?.role === "user" || m?.role === "assistant") && typeof m.content === "string",
      )
      .map((m) => ({ role: m.role, content: m.content.slice(0, 4000) }))
      .slice(-100);
  } catch {
    return [];
  }
}

/** Validates the form and creates the job. Returns the new job's id, or an error message. */
async function create(formData: FormData): Promise<{ jobId: string } | { error: string }> {
  const topic = String(formData.get("topic") ?? "").trim();
  const audience = String(formData.get("audience") ?? "").trim();
  const notes = String(formData.get("notes") ?? "").trim();
  const duration = Number(formData.get("duration_minutes"));

  if (topic.length < 3 || topic.length > 300) {
    return { error: "Topic must be between 3 and 300 characters." };
  }
  if (notes.length > 2000) {
    return { error: "Specifics are limited to 2000 characters." };
  }
  if (!Number.isInteger(duration) || duration < 1 || duration > 30) {
    return { error: "Length must be a whole number of minutes from 1 to 30." };
  }
  const model = String(formData.get("visuals_model") ?? "").trim();
  if (model && (model.length > 200 || !MODEL_NAME.test(model))) {
    return { error: "The model name should look like owner/name (or owner/name:version)." };
  }

  const { job, error } = await createJob({
    topic,
    audience: audience || "a general audience",
    duration_minutes: duration,
    notes,
    voiceover: formData.get("voiceover") === "on",
    make_video: formData.get("make_video") === "on",
    require_approval: formData.get("require_approval") === "on",
    require_video_approval: formData.get("require_video_approval") === "on",
    visuals: parseVisuals(formData.get("visuals")),
    visuals_model: model || null,
    conversation: parseConversation(formData.get("conversation")),
  });
  if (error || !job) {
    return { error: error ?? "Could not create the job." };
  }
  return { jobId: job.id };
}

/** The plain form: creates the job and opens it. */
export async function createJobAction(
  _prev: FormState,
  formData: FormData,
): Promise<FormState> {
  const result = await create(formData);
  if ("error" in result) return { error: result.error };
  redirect(`/jobs/${result.jobId}`);
}

/** The chat form: creates the job, saving the chat with it, and hands the id back so the chat
 *  can clear itself before the job page opens. */
export async function createJobFromChatAction(
  _prev: FormState,
  formData: FormData,
): Promise<FormState> {
  const result = await create(formData);
  return "error" in result ? { error: result.error } : { error: null, jobId: result.jobId };
}

/** Starts a new job with the same settings as an existing one. */
export async function rerunJobAction(id: string): Promise<FormState> {
  const { job, error } = await getJob(id);
  if (error || !job) {
    return { error: error ?? "Job not found." };
  }
  const { job: created, error: createError } = await createJob(job.request);
  if (createError || !created) {
    return { error: createError ?? "Could not start the job." };
  }
  redirect(`/jobs/${created.id}`);
}

/** Bound to a job id in the detail page: `action={decideJobAction.bind(null, id, "approve")}`. */
export async function decideJobAction(
  id: string,
  decision: "approve" | "reject" | "finish" | "resume" | "stop",
): Promise<void> {
  await decideJob(id, decision);
  refresh();
}
