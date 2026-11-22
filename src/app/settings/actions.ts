"use server";

import { refresh } from "next/cache";
import { resetVisualsSettings, saveVisualsSettings } from "@/lib/api";
import type { VisualsSettings } from "@/lib/settings";

export interface SettingsState {
  error: string | null;
  saved: boolean;
}

function parseJson(text: string, label: string): Record<string, unknown> {
  let value: unknown;
  try {
    value = text.trim() ? JSON.parse(text) : {};
  } catch {
    throw new Error(`${label} is not valid JSON.`);
  }
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`${label} must be a JSON object like {"key": "value"}.`);
  }
  return value as Record<string, unknown>;
}

export async function saveVisualsAction(
  _prev: SettingsState,
  formData: FormData,
): Promise<SettingsState> {
  const text = (name: string) => String(formData.get(name) ?? "").trim();
  const models = (prefix: "fal" | "replicate") => ({
    image_model: text(`${prefix}_image_model`),
    image_input: parseJson(text(`${prefix}_image_input`), `The ${prefix} image input`),
    video_model: text(`${prefix}_video_model`),
    video_input: parseJson(text(`${prefix}_video_input`), `The ${prefix} video input`),
  });

  let values: VisualsSettings;
  try {
    values = {
      default: text("default") as VisualsSettings["default"],
      provider: text("provider") as VisualsSettings["provider"],
      style: text("style") || null,
      footage_folder: text("footage_folder") || null,
      fallback: text("fallback") as VisualsSettings["fallback"],
      max_ai_scenes: Number(text("max_ai_scenes")),
      image_motion: text("image_motion") as VisualsSettings["image_motion"],
      timeout_seconds: Number(text("timeout_seconds")),
      concurrency: Number(text("concurrency")),
      fal: models("fal"),
      replicate: models("replicate"),
    };
  } catch (e) {
    return { error: (e as Error).message, saved: false };
  }

  const { error } = await saveVisualsSettings(values);
  if (error) return { error, saved: false };
  refresh();
  return { error: null, saved: true };
}

export async function resetVisualsAction(): Promise<SettingsState> {
  const { error } = await resetVisualsSettings();
  if (error) return { error, saved: false };
  refresh();
  return { error: null, saved: true };
}
