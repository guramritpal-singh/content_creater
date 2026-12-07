"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useActionState, useEffect, useRef, useState, useTransition } from "react";
import { createJobFromChatAction, type FormState } from "@/app/jobs/actions";
import { sendBriefMessage } from "@/app/jobs/brief-actions";
import { deleteChatAction, loadChatAction, saveChatAction } from "@/app/jobs/chat-history-actions";
import {
  EMPTY_BRIEF,
  GREETING,
  VISUALS_OPTIONS,
  type Brief,
  type ChatMessage,
  type VisualsMode,
} from "@/lib/brief";
import type { ChatSummary } from "@/lib/chats";
import type { VisualsSettings } from "@/lib/settings";
import ModelPicker from "@/components/ModelPicker";

type Line = ChatMessage | { role: "error"; content: string };

// Chats live in the database. The browser only remembers which one was open, and the old
// whole-chat key is read once to move a chat from before this existed into the database.
const ACTIVE_KEY = "content-studio.brief-chat.active.v2";
const LEGACY_KEY = "content-studio.brief-chat.v1";
const MAX_SENT = 38; // the API accepts at most 40 messages per request
const SUGGESTIONS = [
  "Explain how vector databases work",
  "A 3-minute product demo for a new app",
  "Why the sky is blue, for kids",
];

const INPUT =
  "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950";

const isChat = (line: Line): line is ChatMessage => line.role !== "error";

const when = (iso: string) =>
  new Date(iso).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" });

const GREETING_LINE: Line = { role: "assistant", content: GREETING };

/** Chat that builds a brief with Claude; the panel beside it is the job form, kept in sync.
 *  Chats are saved in the database as they go, and listed on the left to reopen later. */
export default function BriefChat({
  defaultLabel,
  initialChats = [],
  visualsSettings,
}: {
  defaultLabel?: string;
  initialChats?: ChatSummary[];
  visualsSettings?: VisualsSettings;
}) {
  const [lines, setLines] = useState<Line[]>([GREETING_LINE]);
  const [brief, setBrief] = useState<Brief>(EMPTY_BRIEF);
  const [ready, setReady] = useState(false);
  const [draft, setDraft] = useState("");
  const [restored, setRestored] = useState(false);
  const [chats, setChats] = useState<ChatSummary[]>(initialChats);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [thinking, startThinking] = useTransition();
  const router = useRouter();

  // The latest state, for code that runs after an await (saving, creating the job).
  const latest = useRef({ lines, brief, ready });
  const activeRef = useRef<string | null>(null);
  const skipSave = useRef(false); // set when a chat was just opened, so opening it is not a "change"
  useEffect(() => {
    latest.current = { lines, brief, ready };
  });

  function remember(id: string | null) {
    activeRef.current = id;
    setActiveId(id);
    try {
      if (id) localStorage.setItem(ACTIVE_KEY, id);
      else localStorage.removeItem(ACTIVE_KEY);
    } catch {
      /* the chat is saved in the database either way */
    }
  }

  const [formState, formAction, creating] = useActionState<FormState, FormData>(
    async (previous, formData) => {
      const result = await createJobFromChatAction(previous, formData);
      if (result.jobId) {
        // Keep the chat in the list, marked with its job, then start over for the next video.
        const { lines: l, brief: b, ready: r } = latest.current;
        const saved = await saveChatAction(activeRef.current, l.filter(isChat), b, r, result.jobId);
        if (saved) setChats(saved.chats);
        startNewChat();
        router.push(`/jobs/${result.jobId}`);
      }
      return result;
    },
    { error: null },
  );
  const endRef = useRef<HTMLDivElement>(null);

  function show(messages: ChatMessage[], b: Brief, isReady: boolean, id: string | null) {
    skipSave.current = true;
    setLines(messages.length ? messages : [GREETING_LINE]);
    setBrief({ ...EMPTY_BRIEF, ...b });
    setReady(isReady);
    setDraft("");
    remember(id);
  }

  // On load: reopen the chat that was open, or move an older browser-only chat into the database.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const id = localStorage.getItem(ACTIVE_KEY);
        if (id && initialChats.some((c) => c.id === id)) {
          const chat = await loadChatAction(id);
          if (chat && !cancelled) show(chat.messages, chat.brief, chat.ready, chat.id);
        } else {
          const old = JSON.parse(localStorage.getItem(LEGACY_KEY) ?? "null");
          if (old?.lines?.length > 1) {
            const messages = (old.lines as Line[]).filter(isChat);
            const saved = await saveChatAction(null, messages, { ...EMPTY_BRIEF, ...old.brief }, Boolean(old.ready));
            if (saved && !cancelled) {
              setChats(saved.chats);
              show(messages, { ...EMPTY_BRIEF, ...old.brief }, Boolean(old.ready), saved.id ?? null);
            }
          }
          localStorage.removeItem(LEGACY_KEY);
        }
      } catch {
        /* start fresh */
      }
      if (!cancelled) setRestored(true);
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once, on load
  }, []);

  // Save as the chat goes: shortly after the last change, so typing in the brief is not one save per key.
  useEffect(() => {
    if (!restored) return;
    if (skipSave.current) {
      skipSave.current = false;
      return;
    }
    const worthSaving = lines.some((l) => l.role === "user") || brief.topic.trim().length > 0;
    if (!worthSaving) return;
    const timer = setTimeout(async () => {
      const saved = await saveChatAction(activeRef.current, lines.filter(isChat), brief, ready);
      if (!saved) return;
      setChats(saved.chats);
      if (saved.id && saved.id !== activeRef.current) remember(saved.id);
    }, 700);
    return () => clearTimeout(timer);
  }, [lines, brief, ready, restored]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [lines, thinking]);

  async function openChat(id: string) {
    if (id === activeRef.current || thinking) return;
    const chat = await loadChatAction(id);
    if (chat) show(chat.messages, chat.brief, chat.ready, chat.id);
  }

  async function removeChat(chat: ChatSummary) {
    if (!window.confirm(`Delete this chat?\n\n${chat.title}`)) return;
    const result = await deleteChatAction(chat.id);
    setChats(result.chats);
    if (chat.id === activeRef.current) startNewChat();
  }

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

  function startNewChat() {
    skipSave.current = true;
    setLines([GREETING_LINE]);
    setBrief(EMPTY_BRIEF);
    setReady(false);
    setDraft("");
    remember(null);
  }

  const edit = <K extends keyof Brief>(key: K, value: Brief[K]) =>
    setBrief((b) => ({ ...b, [key]: value }));
  const canCreate = brief.topic.trim().length >= 3 && !creating;
  const started = lines.length > 1;

  return (
    <div className="grid gap-4 lg:grid-cols-[14rem_minmax(0,3fr)_minmax(0,2fr)]">
      {/* Saved chats */}
      <aside
        aria-label="Saved chats"
        className="flex max-h-[34rem] flex-col rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-3 py-3 dark:border-slate-800">
          <h2 className="font-semibold">Chats</h2>
          <button
            type="button"
            onClick={startNewChat}
            disabled={!started && !brief.topic}
            className="rounded-md border border-slate-300 px-2 py-0.5 text-xs hover:bg-slate-100 disabled:opacity-50 dark:border-slate-600 dark:hover:bg-slate-800"
          >
            + New
          </button>
        </div>
        {chats.length === 0 ? (
          <p className="px-3 py-4 text-xs text-slate-500 dark:text-slate-400">
            Your chats are saved here as you go, so you can come back to them.
          </p>
        ) : (
          <ul className="overflow-y-auto">
            {chats.map((c) => (
              <li
                key={c.id}
                className={`group flex items-start gap-1 border-b border-slate-100 last:border-b-0 dark:border-slate-800 ${
                  c.id === activeId ? "bg-red-50 dark:bg-red-950/30" : ""
                }`}
              >
                <button
                  type="button"
                  onClick={() => openChat(c.id)}
                  aria-current={c.id === activeId}
                  className="min-w-0 flex-1 px-3 py-2 text-left hover:bg-slate-50 dark:hover:bg-slate-800/50"
                >
                  <span className="block truncate text-sm font-medium">{c.title}</span>
                  <span className="block text-[11px] text-slate-500 dark:text-slate-400">
                    {when(c.updated_at)}
                  </span>
                </button>
                <span className="flex shrink-0 flex-col items-end gap-1 py-2 pr-2">
                  {c.job_id && (
                    <Link
                      href={`/jobs/${c.job_id}`}
                      title="Open the job made from this chat"
                      className="rounded bg-green-100 px-1.5 py-0.5 text-[10px] font-medium text-green-700 hover:underline dark:bg-green-950 dark:text-green-300"
                    >
                      Job
                    </Link>
                  )}
                  <button
                    type="button"
                    onClick={() => removeChat(c)}
                    aria-label={`Delete chat: ${c.title}`}
                    title="Delete"
                    className="text-xs text-slate-400 opacity-0 group-hover:opacity-100 hover:text-red-600 focus:opacity-100"
                  >
                    ✕
                  </button>
                </span>
              </li>
            ))}
          </ul>
        )}
      </aside>

      {/* Conversation */}
      <section
        aria-label="Chat"
        className="flex flex-col rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <h2 className="font-semibold">Plan your video</h2>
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
        className="space-y-3 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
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
          {brief.make_video && (
            <ModelPicker
              mode={brief.visuals}
              visuals={visualsSettings}
              className="w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-700 dark:bg-slate-900"
            />
          )}
        </fieldset>

        {/* The chat is saved with the job as its source. */}
        <input
          type="hidden"
          name="conversation"
          value={JSON.stringify(lines.filter(isChat))}
        />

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
