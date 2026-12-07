"use client";

import { useActionState, useState } from "react";
import { createJobAction, type FormState } from "@/app/jobs/actions";
import ModelPicker from "@/components/ModelPicker";
import { VISUALS_OPTIONS, type VisualsMode } from "@/lib/brief";
import type { VisualsSettings } from "@/lib/settings";

const INPUT =
  "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950";

export default function NewJobForm({
  defaultLabel,
  visualsSettings,
}: {
  defaultLabel?: string;
  visualsSettings?: VisualsSettings;
}) {
  const [state, action, pending] = useActionState<FormState, FormData>(
    createJobAction,
    { error: null },
  );
  const [visuals, setVisuals] = useState<VisualsMode>("default");

  return (
    <form action={action} className="space-y-4">

      <div>
        <label htmlFor="topic" className="mb-1 block text-sm font-medium">
          Topic
        </label>
        <input
          id="topic"
          name="topic"
          required
          minLength={3}
          maxLength={300}
          placeholder="e.g. How RAG works"
          className={INPUT}
        />
      </div>

      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="audience" className="mb-1 block text-sm font-medium">
            Audience
          </label>
          <input
            id="audience"
            name="audience"
            placeholder="a general audience"
            className={INPUT}
          />
        </div>
        <div>
          <label htmlFor="duration_minutes" className="mb-1 block text-sm font-medium">
            Length (minutes)
          </label>
          <input
            id="duration_minutes"
            name="duration_minutes"
            type="number"
            min={1}
            max={30}
            defaultValue={5}
            required
            className={INPUT}
          />
        </div>
      </div>

      <div>
        <label htmlFor="notes" className="mb-1 block text-sm font-medium">
          Specifics <span className="font-normal text-slate-500">(optional)</span>
        </label>
        <textarea
          id="notes"
          name="notes"
          rows={3}
          maxLength={2000}
          placeholder="Tone, points to cover, things to avoid"
          className={INPUT}
        />
      </div>

      <div className="flex flex-wrap gap-6 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" name="voiceover" defaultChecked /> Voiceover (ElevenLabs)
        </label>
        <label className="flex items-center gap-2">
          <input type="checkbox" name="make_video" defaultChecked /> Assemble video
        </label>
      </div>


      <div>
        <label htmlFor="visuals" className="mb-1 block text-sm font-medium">
          Visuals
        </label>
        <select
          id="visuals"
          name="visuals"
          value={visuals}
          onChange={(e) => setVisuals(e.target.value as VisualsMode)}
          className={INPUT}
        >
          {VISUALS_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.value === "default" && defaultLabel ? `Pipeline default: ${defaultLabel}` : o.label}
            </option>
          ))}
        </select>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          What the video shows behind the narration. AI options need FAL_KEY or
          REPLICATE_API_TOKEN on the backend and fall back to stock footage per scene on errors.
        </p>
      </div>

      <ModelPicker mode={visuals} visuals={visualsSettings} className={INPUT} />

      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" name="require_approval" defaultChecked className="mt-1" />
        <span>
          Ask for my approval before voiceover and video
          <span className="block text-xs text-slate-500 dark:text-slate-400">
            You review the script first, so no voiceover credits are spent on a draft you
            don&apos;t like.
          </span>
        </span>
      </label>

      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" name="require_video_approval" defaultChecked className="mt-1" />
        <span>
          Ask before rendering the video
          <span className="block text-xs text-slate-500 dark:text-slate-400">
            Pauses after the voiceover so you can listen first, then render the video or finish
            with just the audio. Only applies when both voiceover and video are on.
          </span>
        </span>
      </label>

      {state.error && (
        <p role="alert" className="text-sm text-red-600 dark:text-red-400">
          {state.error}
        </p>
      )}

      <button
        type="submit"
        disabled={pending}
        className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60"
      >
        {pending ? "Starting…" : "Generate"}
      </button>
    </form>
  );
}
