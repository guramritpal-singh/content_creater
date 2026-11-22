/** Types shared by the chat UI (client) and the server actions that talk to the API. */

export type VisualsMode = "default" | "plain" | "stock" | "own" | "ai_image" | "ai_video";

export const VISUALS_OPTIONS: { value: VisualsMode; label: string }[] = [
  { value: "default", label: "Pipeline default" },
  { value: "plain", label: "Plain background (free)" },
  { value: "own", label: "My footage (free, clips named by scene number)" },
  { value: "stock", label: "Stock footage (free, Pexels or Pixabay)" },
  { value: "ai_image", label: "AI images (paid, one per scene)" },
  { value: "ai_video", label: "AI video clips (paid, slower, costs more)" },
];

export interface Brief {
  topic: string;
  audience: string;
  duration_minutes: number;
  notes: string;
  voiceover: boolean;
  make_video: boolean;
  require_approval: boolean;
  require_video_approval: boolean;
  visuals: VisualsMode;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export type ChatResult =
  | { ok: true; reply: string; brief: Brief; ready: boolean }
  | { ok: false; error: string };

export const EMPTY_BRIEF: Brief = {
  topic: "",
  audience: "",
  duration_minutes: 5,
  notes: "",
  voiceover: true,
  make_video: true,
  require_approval: true,
  require_video_approval: true,
  visuals: "default",
};

export const GREETING =
  "Hi! Tell me about the video you'd like to make. A rough idea is enough — I'll ask about the audience, length and any specifics, and we'll build the brief together.";
