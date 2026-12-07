/** Suggested AI models for the job form's model picker. Any other model can be typed in. */

import type { VisualsSettings } from "@/lib/settings";

export type AiKind = "image" | "video";

export interface ModelChoice {
  id: string;
  note: string;
}

/** Text-to-image / text-to-video models only: models that animate a picture need one we don't send. */
const SUGGESTED: Record<VisualsSettings["provider"], Record<AiKind, ModelChoice[]>> = {
  replicate: {
    video: [
      { id: "bytedance/seedance-1-lite", note: "cheap, quick" },
      { id: "bytedance/seedance-1-pro-fast", note: "good, quick" },
      { id: "bytedance/seedance-1-pro", note: "better quality" },
      { id: "bytedance/seedance-2.0-fast", note: "newer Seedance" },
      { id: "bytedance/seedance-2.0", note: "newer Seedance, best quality" },
      { id: "kwaivgi/kling-v2.5-turbo-pro", note: "strong motion" },
      { id: "kwaivgi/kling-v2.6", note: "strong motion, realistic" },
      { id: "google/veo-3.1-fast", note: "high quality, expensive" },
      { id: "pixverse/pixverse-v5", note: "stylised" },
      { id: "minimax/video-01", note: "older, reliable" },
    ],
    image: [
      { id: "black-forest-labs/flux-schnell", note: "cheap, quick" },
      { id: "black-forest-labs/flux-dev", note: "better detail" },
      { id: "google/nano-banana", note: "good at following prompts" },
      { id: "bytedance/seedream-4", note: "high quality" },
    ],
  },
  fal: { video: [], image: [] },
};

export function aiKind(mode: string): AiKind | null {
  return mode === "ai_image" ? "image" : mode === "ai_video" ? "video" : null;
}

/** The configured model first, then the suggestions, without repeats. */
export function modelChoices(visuals: VisualsSettings, kind: AiKind): {
  configured: string;
  others: ModelChoice[];
} {
  const service = visuals[visuals.provider];
  const configured = kind === "image" ? service.image_model : service.video_model;
  return {
    configured,
    others: SUGGESTED[visuals.provider][kind].filter((m) => m.id !== configured),
  };
}

/** The same rule as the backend: owner/name, fal's a/b/c, or Replicate's owner/name:version. */
export const MODEL_NAME = /^[A-Za-z0-9][\w.-]*(\/[A-Za-z0-9][\w.-]*)+(:[A-Za-z0-9]+)?$/;
