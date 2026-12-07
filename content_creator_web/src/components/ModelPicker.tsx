"use client";

import { useState } from "react";
import { aiKind, modelChoices } from "@/lib/models";
import { PROVIDER_LABEL, type VisualsSettings } from "@/lib/settings";

const OTHER = "__other__";

/**
 * Which AI model makes this job's pictures or clips. Shown only when the job's visuals are AI.
 * Posts `visuals_model`: empty means the model in the pipeline settings.
 */
export default function ModelPicker({
  mode,
  visuals,
  className,
}: {
  /** The job's visuals choice; "default" means the pipeline's default mode. */
  mode: string;
  visuals?: VisualsSettings;
  className?: string;
}) {
  const [choice, setChoice] = useState("");
  const [typed, setTyped] = useState("");
  if (!visuals) return null;
  const kind = aiKind(mode === "default" ? visuals.default : mode);
  if (!kind) return null;

  const { configured, others } = modelChoices(visuals, kind);
  const provider = PROVIDER_LABEL[visuals.provider];

  return (
    <div className="space-y-1">
      <label htmlFor="visuals_model_choice" className="block text-sm font-medium">
        {kind === "video" ? "Video model" : "Image model"}{" "}
        <span className="font-normal text-slate-500">({provider})</span>
      </label>
      <select
        id="visuals_model_choice"
        value={choice}
        onChange={(e) => setChoice(e.target.value)}
        className={className}
      >
        <option value="">Pipeline setting: {configured}</option>
        {others.map((m) => (
          <option key={m.id} value={m.id}>
            {m.id} ({m.note})
          </option>
        ))}
        <option value={OTHER}>Other model…</option>
      </select>
      {choice === OTHER && (
        <input
          aria-label="Model name"
          value={typed}
          onChange={(e) => setTyped(e.target.value)}
          placeholder={visuals.provider === "replicate" ? "owner/name or owner/name:version" : "fal-ai/…"}
          maxLength={200}
          pattern="[A-Za-z0-9][\w.\-]*(/[A-Za-z0-9][\w.\-]*)+(:[A-Za-z0-9]+)?"
          title="A model name such as owner/name"
          required
          className={className}
        />
      )}
      <input type="hidden" name="visuals_model" value={choice === OTHER ? typed.trim() : choice} />
      <p className="text-xs text-slate-500 dark:text-slate-400">
        {kind === "video" ? "Must make video from text" : "Must make pictures from text"}. Prices differ a
        lot between models: check its page on {provider} first. The extra settings in the pipeline
        settings are sent with it; if the model rejects them, its scenes use the fallback.
      </p>
    </div>
  );
}
