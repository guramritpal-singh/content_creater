"use client";

import { useActionState, useEffect, useRef, useState, useTransition } from "react";
import { createJobAction, type FormState } from "@/app/jobs/actions";
import { sendBriefMessage } from "@/app/jobs/brief-actions";
import {
  EMPTY_BRIEF,
  GREETING,
  VISUALS_OPTIONS,
  type Brief,
  type ChatMessage,
  type VisualsMode,
} from "@/lib/brief";

type Line = ChatMessage | { role: "error"; content: string };

const STORAGE_KEY = "content-studio.brief-chat.v1";
const MAX_SENT = 38; // the API accepts at most 40 messages per request
const SUGGESTIONS = [
  "Explain how vector databases work",
  "A 3-minute product demo for a new app",
  "Why the sky is blue, for kids",
];

const INPUT =
  "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950";

const isChat = (line: Line): line is ChatMessage => line.role !== "error";

/** Chat that builds a brief with Claude; the panel beside it is the job form, kept in sync. */
export default function BriefChat({ defaultLabel }: { defaultLabel?: string }) {
  const [lines, setLines] = useState<Line[]>([{ role: "assistant", content: GREETING }]);
  const [brief, setBrief] = useState<Brief>(EMPTY_BRIEF);
  const [ready, setReady] = useState(false);
  const [draft, setDraft] = useState("");
  const [restored, setRestored] = useState(false);
  const [thinking, startThinking] = useTransition();
  const [formState, formAction, creating] = useActionState<FormState, FormData>(
    createJobAction,
    { error: null },
  );
  const endRef = useRef<HTMLDivElement>(null);

  // Restore an unfinished conversation after a reload (browser storage may be unavailable).
  useEffect(() => {
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
      if (saved?.lines?.length) {
        /* eslint-disable react-hooks/set-state-in-effect --
           one-time restore after hydration: reading localStorage during render would
           make the client differ from the server-rendered HTML */
        setLines(saved.lines);
        setBrief({ ...EMPTY_BRIEF, ...saved.brief });
        setReady(Boolean(saved.ready));
        /* eslint-enable react-hooks/set-state-in-effect */
      }
    } catch {
      /* start fresh */
    }
    setRestored(true);
  }, []);

  useEffect(() => {
    if (!restored) return;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ lines, brief, ready }));
    } catch {
      /* not persisted; the chat still works */
    }
  }, [lines, brief, ready, restored]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [lines, thinking]);

  function send(text: string) {
    const message = text.trim();
    if (!message || thinking) return;
    const history = [...lines.filter(isChat), { role: "user" as const, content: message }];
    setLines((l) => [...l, { role: "user", content: message }]);
    setDraft("");
    startThinking(async () => {
      const result = await sendBriefMessage(history.slice(-MAX_SENT), brief);
      if (result.ok) {
        setLines((l) => [...l, { role: "assistant", content: result.reply }]);
        setBrief(result.brief);
        setReady(result.ready);
      } else {
        setLines((l) => [...l, { role: "error", content: result.error }]);
      }
    });
  }

  function reset() {
    setLines([{ role: "assistant", content: GREETING }]);
    setBrief(EMPTY_BRIEF);
    setReady(false);
    setDraft("");
  }

  const edit = <K extends keyof Brief>(key: K, value: Brief[K]) =>
    setBrief((b) => ({ ...b, [key]: value }));
  const canCreate = brief.topic.trim().length >= 3 && !creating;
  const started = lines.length > 1;

  return (
    <div className="grid gap-4 lg:grid-cols-5">
      {/* Conversation */}
      <section
        aria-label="Chat"
        className="flex flex-col rounded-lg border border-slate-200 bg-white lg:col-span-3 dark:border-slate-800 dark:bg-slate-900"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <h2 className="font-semibold">Plan your video</h2>
          {started && (
            <button
              type="button"
              onClick={reset}
              className="text-xs text-slate-500 hover:underline dark:text-slate-400"
            >
              New chat
            </button>
          )}
        </div>

        <div
          role="log"
          aria-live="polite"
          className="h-[26rem] space-y-3 overflow-y-auto px-4 py-4"
        >
          {lines.map((line, i) => (
            <div key={i} className={line.role === "user" ? "flex justify-end" : "flex"}>
              <div
                className={`max-w-[85%] rounded-2xl px-3.5 py-2 text-sm whitespace-pre-wrap ${
                  line.role === "user"
                    ? "bg-red-600 text-white"
                    : line.role === "error"
                      ? "border border-red-300 bg-red-50 text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
                      : "bg-slate-100 dark:bg-slate-800"
                }`}
              >
                {line.content}
              </div>
            </div>
          ))}
          {thinking && (
            <div className="flex">
              <div className="animate-pulse rounded-2xl bg-slate-100 px-3.5 py-2 text-sm text-slate-500 dark:bg-slate-800">
                Thinking…
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        {!started && (
          <div className="flex flex-wrap gap-2 px-4 pb-2">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => send(s)}
                className="rounded-full border border-slate-300 px-3 py-1 text-xs hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
              >
                {s}
              </button>
            ))}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            send(draft);
          }}
          className="flex items-end gap-2 border-t border-slate-200 p-3 dark:border-slate-800"
        >
          <label htmlFor="chat-input" className="sr-only">
            Message
          </label>
          <textarea
            id="chat-input"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send(draft);
              }
            }}
            rows={2}
            maxLength={4000}
            placeholder="Describe your video, or answer the question above…"
            className={`${INPUT} resize-none`}
          />
          <button
            type="submit"
            disabled={thinking || !draft.trim()}
            className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            Send
          </button>
        </form>
      </section>

      {/* The brief: the job form, filled in by the chat and editable by hand */}
      <form
        action={formAction}
        aria-label="Video brief"
        className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 lg:col-span-2 dark:border-slate-800 dark:bg-slate-900"
      >
        <div className="flex items-center justify-between">
          <h2 className="font-semibold">Brief</h2>
          <span
            className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
              ready
                ? "bg-green-100 text-green-700 dark:bg-green-950 dark:text-green-300"
                : "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
            }`}
          >
            {ready ? "Ready to create" : "Draft"}
          </span>
        </div>

        <div>
          <label htmlFor="brief-topic" className="mb-1 block text-sm font-medium">
            Topic
          </label>
          <input
            id="brief-topic"
            name="topic"
            value={brief.topic}
            onChange={(e) => edit("topic", e.target.value)}
            maxLength={300}
            placeholder="Not set yet"
            className={INPUT}
          />
        </div>

        <div className="grid grid-cols-3 gap-3">
          <div className="col-span-2">
            <label htmlFor="brief-audience" className="mb-1 block text-sm font-medium">
              Audience
            </label>
            <input
              id="brief-audience"
              name="audience"
              value={brief.audience}
              onChange={(e) => edit("audience", e.target.value)}
              maxLength={200}
              placeholder="Not set yet"
              className={INPUT}
            />
          </div>
          <div>
            <label htmlFor="brief-minutes" className="mb-1 block text-sm font-medium">
              Minutes
            </label>
            <input
              id="brief-minutes"
              name="duration_minutes"
              type="number"
              min={1}
              max={30}
              value={brief.duration_minutes}
              onChange={(e) => edit("duration_minutes", Number(e.target.value))}
              className={INPUT}
            />
          </div>
        </div>

        <div>
          <label htmlFor="brief-notes" className="mb-1 block text-sm font-medium">
            Specifics <span className="font-normal text-slate-500">(context for the writers)</span>
          </label>
          <textarea
            id="brief-notes"
            name="notes"
            value={brief.notes}
            onChange={(e) => edit("notes", e.target.value)}
            rows={6}
            maxLength={2000}
            placeholder="A compact summary of the chat appears here and updates as you talk. You can edit it, and the writers use exactly this text."
            className={INPUT}
          />
        </div>

        <fieldset className="space-y-1.5 text-sm">
          <legend className="sr-only">Options</legend>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              name="voiceover"
              checked={brief.voiceover}
              onChange={(e) => edit("voiceover", e.target.checked)}
            />
            Voiceover (ElevenLabs)
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              name="make_video"
              checked={brief.make_video}
              onChange={(e) => edit("make_video", e.target.checked)}
            />
            Assemble video
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              name="require_approval"
              checked={brief.require_approval}
              onChange={(e) => edit("require_approval", e.target.checked)}
            />
            Ask for my approval before voiceover and video
          </label>
          <label
            className={`flex items-center gap-2 ${
              brief.voiceover && brief.make_video ? "" : "opacity-50"
            }`}
            title="After the voiceover, pause so you can listen, then render the video or stop with just the audio"
          >
            <input
              type="checkbox"
              name="require_video_approval"
              checked={brief.require_video_approval}
              disabled={!brief.voiceover || !brief.make_video}
              onChange={(e) => edit("require_video_approval", e.target.checked)}
            />
            Ask before rendering the video (listen first, or stop with audio only)
          </label>
          <label className="flex flex-col gap-1">
            Visuals
            <select
              name="visuals"
              value={brief.visuals}
              onChange={(e) => edit("visuals", e.target.value as VisualsMode)}
              disabled={!brief.make_video}
              className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900"
            >
              {VISUALS_OPTIONS.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.value === "default" && defaultLabel ? `Pipeline default: ${defaultLabel}` : o.label}
                </option>
              ))}
            </select>
          </label>
        </fieldset>

        {formState.error && (
          <p role="alert" className="text-sm text-red-600 dark:text-red-400">
            {formState.error}
          </p>
        )}

        <button
          type="submit"
          disabled={!canCreate}
          className={`w-full rounded-md px-4 py-2 text-sm font-medium disabled:opacity-50 ${
            ready
              ? "bg-green-600 text-white hover:bg-green-700"
              : "bg-red-600 text-white hover:bg-red-700"
          }`}
        >
          {creating ? "Starting…" : "Create job"}
        </button>
        {!ready && canCreate && (
          <p className="text-xs text-slate-500 dark:text-slate-400">
            You can create the job now, or keep chatting to refine it first.
          </p>
        )}
      </form>
    </div>
  );
}
