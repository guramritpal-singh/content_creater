"use client";

import { useActionState, useState, useTransition } from "react";
import {
  resetVisualsAction,
  saveVisualsAction,
  type SettingsState,
} from "@/app/settings/actions";
import { PROVIDER_LABEL, type SettingsView, type VisualsSettings } from "@/lib/settings";

type Mode = VisualsSettings["default"];
type Provider = VisualsSettings["provider"];

const INPUT =
  "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950";
const MONO = `${INPUT} font-mono text-xs`;
const HINT = "mt-1 text-xs text-slate-500 dark:text-slate-400";
const BOX = "space-y-3 rounded-md border border-slate-200 p-4 dark:border-slate-800";

const MODES: { value: Mode; title: string; text: string }[] = [
  {
    value: "plain",
    title: "Plain background",
    text: "Just a solid colour behind the captions. Nothing to set up.",
  },
  {
    value: "own",
    title: "My footage",
    text: "Your own clips or pictures, one per scene, taken from a folder you choose.",
  },
  {
    value: "stock",
    title: "Stock footage",
    text: "Free stock videos from Pexels or Pixabay, chosen from each scene's keywords.",
  },
  {
    value: "ai_image",
    title: "AI images",
    text: "A generated picture for every scene, slowly zoomed. Costs a little per image.",
  },
  {
    value: "ai_video",
    title: "AI video",
    text: "A generated video clip for every scene. Slower, and costs more per scene.",
  },
];

/** Free options first; the AI options are billed by the provider per image or clip. */
const GROUPS: { title: string; note: string; modes: Mode[] }[] = [
  { title: "Free", note: "no per-video cost", modes: ["plain", "own", "stock"] },
  { title: "Paid", note: "billed by fal.ai or Replicate", modes: ["ai_image", "ai_video"] },
];

const json = (value: unknown) => JSON.stringify(value ?? {}, null, 2);

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block max-w-2xl text-sm">
      <span className="mb-1 block font-medium">{label}</span>
      {children}
      {hint && <span className={`block ${HINT}`}>{hint}</span>}
    </label>
  );
}

function KeyBadge({ name, isSet }: { name: string; isSet: boolean }) {
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${
        isSet
          ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
          : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
      }`}
    >
      {name} {isSet ? "is set" : "is not set"}
    </span>
  );
}

/** Edits the visuals settings. Saved to the database; pipeline.yaml is never changed. */
export default function VisualsSettingsForm({ view }: { view: SettingsView }) {
  const [state, action, saving] = useActionState<SettingsState, FormData>(saveVisualsAction, {
    error: null,
    saved: false,
  });
  const [resetting, startReset] = useTransition();
  const v = view.visuals;
  const [mode, setMode] = useState<Mode>(v.default);
  const [provider, setProvider] = useState<Provider>(v.provider);
  const overridden = Object.keys(view.overrides).length > 0;
  const isAi = mode === "ai_image" || mode === "ai_video";

  // Sections that do not apply are hidden, not removed, so every value is still saved.
  const only = (show: boolean) => (show ? "" : "hidden");

  return (
    // The key remounts the form with fresh values after a save or a reset.
    <form action={action} key={JSON.stringify(v)} className="space-y-6">
      {/* 1. Where the pictures come from */}
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">
          What should the video show behind the narration?
        </legend>
        <p className={HINT}>
          This is the default for new jobs. A job can still choose differently when you create it.
        </p>
        {GROUPS.map((g) => (
          <div key={g.title} className="space-y-2 pt-1">
            <h3 className="text-xs font-semibold tracking-wide text-slate-500 uppercase dark:text-slate-400">
              {g.title}
              <span className="ml-2 font-normal tracking-normal normal-case">{g.note}</span>
            </h3>
            <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
          {MODES.filter((m) => g.modes.includes(m.value)).map((m) => (
            <label
              key={m.value}
              className={`flex cursor-pointer gap-3 rounded-md border p-3 text-sm ${
                mode === m.value
                  ? "border-red-500 bg-red-50 dark:border-red-500 dark:bg-red-950/30"
                  : "border-slate-200 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/50"
              }`}
            >
              <input
                type="radio"
                name="default"
                value={m.value}
                checked={mode === m.value}
                onChange={() => setMode(m.value)}
                className="mt-1"
              />
              <span>
                <span className="block font-medium">{m.title}</span>
                <span className="block text-xs text-slate-500 dark:text-slate-400">{m.text}</span>
              </span>
            </label>
          ))}
            </div>
          </div>
        ))}
      </fieldset>

      {/* 2. Settings for the chosen option only */}
      <div className={`${BOX} ${only(mode === "stock")}`}>
        <h3 className="text-sm font-medium">Stock footage</h3>
        <p className="text-sm text-slate-600 dark:text-slate-300">
          Needs a free API key from Pexels or Pixabay in the backend&apos;s{" "}
          <code className="font-mono">.env</code>. Without one, every scene uses the fallback below.
        </p>
        <Field label="Which site" hint="Automatic uses Pexels if its key is set, otherwise Pixabay.">
          <select name="stock_source" defaultValue={v.stock_source} className={INPUT}>
            <option value="auto">Automatic (whichever key is set)</option>
            <option value="pexels">Pexels</option>
            <option value="pixabay">Pixabay</option>
          </select>
        </Field>
        <div className="flex flex-wrap gap-2">
          <KeyBadge name={view.key_names.stock} isSet={view.keys.stock} />
          <KeyBadge name={view.key_names.pixabay} isSet={view.keys.pixabay} />
        </div>
      </div>

      <div className={`${BOX} ${only(mode === "own")}`}>
        <h3 className="text-sm font-medium">My footage</h3>
        <Field
          label="Footage folder"
          hint="A folder on the machine running the backend. Name each file after its scene number: scene_01.mp4, scene_2.mov, 3.png. A scene with no file uses the fallback below."
        >
          <input
            name="footage_folder"
            defaultValue={v.footage_folder ?? ""}
            placeholder="D:\Videos\my-clips"
            className={MONO}
          />
        </Field>
        {view.footage.folder &&
          (view.footage.problem ? (
            <p className="text-xs text-amber-700 dark:text-amber-300">{view.footage.problem}</p>
          ) : (
            <p className="text-xs text-emerald-700 dark:text-emerald-300">
              {view.footage.scenes.length === 0
                ? "The folder exists but has no clips named by scene number yet."
                : `Clips found for scene${view.footage.scenes.length > 1 ? "s" : ""} ${view.footage.scenes.join(", ")}.`}
            </p>
          ))}
      </div>

      <div className={`${BOX} ${only(isAi)}`}>
        <h3 className="text-sm font-medium">
          {mode === "ai_video" ? "AI video" : "AI images"}: which service makes them?
        </h3>
        <div className="flex flex-wrap gap-2">
          {(["fal", "replicate"] as const).map((p) => (
            <label
              key={p}
              className={`flex cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm ${
                provider === p
                  ? "border-red-500 bg-red-50 dark:bg-red-950/30"
                  : "border-slate-200 hover:bg-slate-50 dark:border-slate-800 dark:hover:bg-slate-800/50"
              }`}
            >
              <input
                type="radio"
                name="provider"
                value={p}
                checked={provider === p}
                onChange={() => setProvider(p)}
              />
              <span className="font-medium">{PROVIDER_LABEL[p]}</span>
              <KeyBadge name={view.key_names[p]} isSet={view.keys[p]} />
            </label>
          ))}
        </div>
        <p className={HINT}>
          The key goes in the backend&apos;s <code className="font-mono">.env</code>, never here.
        </p>

        {(["fal", "replicate"] as const).map((p) => {
          const m = v[p];
          return (
            <div key={p} className={`space-y-3 ${only(provider === p)}`}>
              <div className={`space-y-3 ${only(mode === "ai_image")}`}>
                <Field label={`${PROVIDER_LABEL[p]} image model`}>
                  <input name={`${p}_image_model`} defaultValue={m.image_model} className={MONO} />
                </Field>
                <Field
                  label="Extra settings for that model (JSON)"
                  hint="Sent to the model along with the prompt. Leave as is unless the model's page says otherwise."
                >
                  <textarea
                    name={`${p}_image_input`}
                    rows={3}
                    defaultValue={json(m.image_input)}
                    className={MONO}
                  />
                </Field>
              </div>
              <div className={`space-y-3 ${only(mode === "ai_video")}`}>
                <Field label={`${PROVIDER_LABEL[p]} video model`}>
                  <input name={`${p}_video_model`} defaultValue={m.video_model} className={MONO} />
                </Field>
                <Field label="Extra settings for that model (JSON)">
                  <textarea
                    name={`${p}_video_input`}
                    rows={3}
                    defaultValue={json(m.video_input)}
                    className={MONO}
                  />
                </Field>
              </div>
            </div>
          );
        })}

        <Field
          label="Style (optional)"
          hint="Added to every prompt so the scenes look alike, e.g. flat vector illustration, bright colours."
        >
          <input name="style" defaultValue={v.style ?? ""} maxLength={300} className={INPUT} />
        </Field>
      </div>

      {/* 3. Behaviour that applies to everything */}
      <div className={`${BOX} ${only(mode !== "plain")}`}>
        <h3 className="text-sm font-medium">If a scene can&apos;t be made</h3>
        <Field
          label="Then"
          hint="For example when a key is missing, a service is down, or a clip is not in your folder."
        >
          <select name="fallback" defaultValue={v.fallback} className={INPUT}>
            <option value="stock">Use stock footage instead</option>
            <option value="plain">Use a plain background</option>
            <option value="fail">Stop the job with an error</option>
          </select>
        </Field>
      </div>

      <details className={`rounded-md border border-slate-200 dark:border-slate-800 ${only(mode !== "plain")}`}>
        <summary className="cursor-pointer px-4 py-3 text-sm font-medium">More options</summary>
        <div className="grid gap-4 border-t border-slate-200 p-4 sm:grid-cols-2 dark:border-slate-800">
          <Field label="Picture motion" hint="For still pictures (AI images, or pictures in your folder)">
            <select name="image_motion" defaultValue={v.image_motion} className={INPUT}>
              <option value="ken_burns">Slow zoom</option>
              <option value="none">Still</option>
            </select>
          </Field>
          <div className={`grid gap-4 sm:col-span-2 sm:grid-cols-3 ${only(isAi)}`}>
            <Field label="Most AI scenes per video" hint="A cost cap; later scenes use the fallback">
              <input
                name="max_ai_scenes"
                type="number"
                min={1}
                max={100}
                defaultValue={v.max_ai_scenes}
                className={INPUT}
              />
            </Field>
            <Field label="Made at the same time" hint="1 to 8">
              <input
                name="concurrency"
                type="number"
                min={1}
                max={8}
                defaultValue={v.concurrency}
                className={INPUT}
              />
            </Field>
            <Field label="Give up after (seconds)" hint="Per scene, 30 to 3600">
              <input
                name="timeout_seconds"
                type="number"
                min={30}
                max={3600}
                defaultValue={v.timeout_seconds}
                className={INPUT}
              />
            </Field>
          </div>
        </div>
      </details>

      {state.error && (
        <p role="alert" className="text-sm text-red-600 dark:text-red-400">
          {state.error}
        </p>
      )}
      {state.saved && !state.error && (
        <p role="status" className="text-sm text-emerald-700 dark:text-emerald-300">
          Saved. New jobs use these settings.
        </p>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="submit"
          disabled={saving}
          className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60"
        >
          {saving ? "Saving…" : "Save"}
        </button>
        <button
          type="button"
          disabled={!overridden || resetting}
          onClick={() =>
            startReset(async () => {
              await resetVisualsAction();
            })
          }
          className="rounded-md border border-slate-300 px-4 py-2 text-sm hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:hover:bg-slate-800"
        >
          Reset to {view.config_file}
        </button>
        <span className={HINT}>
          {overridden
            ? `Saved settings override ${view.config_file}.`
            : `Nothing saved: ${view.config_file} applies.`}
        </span>
      </div>
    </form>
  );
}
