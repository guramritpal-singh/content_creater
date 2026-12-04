/** Shapes returned by GET /settings/pipeline. */

export interface ModelSettings {
  image_model: string;
  image_input: Record<string, unknown>;
  video_model: string;
  video_input: Record<string, unknown>;
}

export interface VisualsSettings {
  default: "plain" | "stock" | "own" | "ai_image" | "ai_video";
  footage_folder: string | null;
  stock_source: "auto" | "pexels" | "pixabay";
  provider: "fal" | "replicate";
  style: string | null;
  fallback: "stock" | "plain" | "fail";
  max_ai_scenes: number;
  image_motion: "none" | "ken_burns";
  timeout_seconds: number;
  concurrency: number;
  fal: ModelSettings;
  replicate: ModelSettings;
}

export interface SettingsView {
  visuals: VisualsSettings; // what jobs will use
  file: VisualsSettings; // what pipeline.yaml says
  overrides: Record<string, unknown>; // what was saved from the Settings page
  footage: { folder: string | null; problem: string | null; scenes: number[] };
  keys: { fal: boolean; replicate: boolean; stock: boolean; pixabay: boolean };
  key_names: { fal: string; replicate: string; stock: string; pixabay: string };
  config_file: string;
  error: string | null;
}

export const MODE_LABEL: Record<VisualsSettings["default"], string> = {
  plain: "Plain background",
  own: "My footage",
  stock: "Stock footage",
  ai_image: "AI images",
  ai_video: "AI video",
};

export const PROVIDER_LABEL: Record<VisualsSettings["provider"], string> = {
  fal: "fal.ai",
  replicate: "Replicate",
};

/** "AI images via fal.ai (fal-ai/flux/schnell)", for hints next to the job form. */
export function describeVisuals(v: VisualsSettings): string {
  if (v.default === "ai_image" || v.default === "ai_video") {
    const models = v[v.provider];
    const model = v.default === "ai_image" ? models.image_model : models.video_model;
    return `${MODE_LABEL[v.default]} via ${PROVIDER_LABEL[v.provider]} (${model})`;
  }
  if (v.default === "own") return `My footage (${v.footage_folder ?? "no folder set"})`;
  return MODE_LABEL[v.default];
}

export interface CredentialRow {
  name: string;
  purpose: string;
  set: boolean;
  source: "database" | "env" | null;
}

export interface CredentialsView {
  keys: CredentialRow[];
  api_protected: boolean;
}
