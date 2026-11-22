"use server";

import { refresh } from "next/cache";
import { redirect } from "next/navigation";
import { createJob, decideJob, getJob } from "@/lib/api";

export interface FormState {
  error: string | null;
}

const VISUALS = ["default", "plain", "stock", "own", "ai_image", "ai_video"] as const;

function parseVisuals(value: FormDataEntryValue | null) {
  return VISUALS.find((v) => v === value) ?? "default";
}

export async function createJobAction(
  _prev: FormState,
  formData: FormData,
): Promise<FormState> {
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
  });
  if (error || !job) {
    return { error: error ?? "Could not create the job." };
  }
  redirect(`/jobs/${job.id}`);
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
