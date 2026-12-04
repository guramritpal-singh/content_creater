"use client";

import Link from "next/link";
import { useActionState, useState } from "react";
import { publishVideoAction, type PublishState } from "@/app/publish/actions";
import { fileUrl } from "@/lib/files";
import { megabytes, type PublishDetail } from "@/lib/publish";

const INPUT =
  "w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950";

/** The publish form for one finished video, prefilled from the title package the agents wrote. */
export default function PublishForm({ detail }: { detail: PublishDetail }) {
  const [state, action, sending] = useActionState<PublishState, FormData>(
    publishVideoAction.bind(null, detail.job_id),
    { error: null },
  );
  const [title, setTitle] = useState(detail.defaults.title);
  const youtube = detail.platforms.find((p) => p.name === "youtube");
  const [chosen, setChosen] = useState<string[]>(youtube?.connected ? ["youtube"] : []);
  const toggle = (name: string) =>
    setChosen((c) => (c.includes(name) ? c.filter((n) => n !== name) : [...c, name]));

  return (
    <form action={action} className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.6fr)]">
      {/* The video and where it goes */}
      <div className="space-y-4">
        <video
          controls
          preload="metadata"
          src={fileUrl(detail.job_id, "video/final.mp4")}
          className="aspect-video w-full rounded-lg bg-black"
        />
        <p className="text-xs text-slate-500 dark:text-slate-400">
          final.mp4 · {megabytes(detail.size_bytes)} ·{" "}
          <Link href={`/jobs/${detail.job_id}`} className="font-mono hover:underline">
            job {detail.job_id}
          </Link>
        </p>

        <fieldset className="space-y-2">
          <legend className="mb-1 text-sm font-medium">Publish to</legend>
          {detail.platforms.map((p) => {
            const usable = p.available && p.connected;
            return (
              <label
                key={p.name}
                className={`flex items-center gap-3 rounded-lg border p-3 text-sm ${
                  chosen.includes(p.name)
                    ? "border-red-500 bg-red-50 dark:bg-red-950/30"
                    : "border-slate-200 dark:border-slate-800"
                } ${usable ? "cursor-pointer" : "opacity-70"}`}
              >
                <input
                  type="checkbox"
                  name="platforms"
                  value={p.name}
                  checked={chosen.includes(p.name)}
                  disabled={!usable}
                  onChange={() => toggle(p.name)}
                />
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">{p.label}</span>
                  <span className="block text-xs text-slate-500 dark:text-slate-400">
                    {!p.available
                      ? p.note
                      : p.connected
                        ? p.account
                        : (p.problem ?? "Not connected yet.")}
                  </span>
                </span>
                {!p.available && (
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-500 dark:bg-slate-800">
                    Coming soon
                  </span>
                )}
                {p.available && !p.connected && (
                  <Link
                    href={p.configured ? "/publish/connections" : "/settings/connectors"}
                    className="text-xs text-red-700 hover:underline dark:text-red-300"
                  >
                    {p.configured ? "Connect" : "Set up"}
                  </Link>
                )}
              </label>
            );
          })}
        </fieldset>
      </div>

      {/* The details */}
      <div className="space-y-4">
        <div>
          <label htmlFor="title" className="mb-1 flex justify-between text-sm font-medium">
            Title
            <span className="font-normal text-slate-500">{title.length} / 100</span>
          </label>
          <input
            id="title"
            name="title"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            maxLength={100}
            className={INPUT}
          />
        </div>
        <div>
          <label htmlFor="description" className="mb-1 block text-sm font-medium">
            Description
          </label>
          <textarea
            id="description"
            name="description"
            rows={8}
            maxLength={5000}
            defaultValue={detail.defaults.description}
            className={INPUT}
          />
        </div>
        <div>
          <label htmlFor="tags" className="mb-1 block text-sm font-medium">
            Tags <span className="font-normal text-slate-500">(separated by commas)</span>
          </label>
          <input
            id="tags"
            name="tags"
            defaultValue={detail.defaults.tags.join(", ")}
            className={INPUT}
          />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label htmlFor="visibility" className="mb-1 block text-sm font-medium">
              Visibility
            </label>
            <select id="visibility" name="visibility" defaultValue="private" className={INPUT}>
              <option value="private">Private (only you)</option>
              <option value="unlisted">Unlisted (anyone with the link)</option>
              <option value="public">Public</option>
            </select>
          </div>
          <label className="flex items-end gap-2 pb-2 text-sm">
            <input type="checkbox" name="made_for_kids" />
            <span>
              Made for kids
              <span className="block text-xs text-slate-500 dark:text-slate-400">
                YouTube requires you to say whether the video is made for kids.
              </span>
            </span>
          </label>
        </div>

        {state.error && (
          <p role="alert" className="text-sm text-red-600 dark:text-red-400">
            {state.error}
          </p>
        )}

        <div className="flex flex-wrap items-center justify-end gap-3">
          <Link href="/publish" className="text-sm text-slate-600 hover:underline dark:text-slate-300">
            Cancel
          </Link>
          <button
            type="submit"
            disabled={sending || chosen.length === 0}
            className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-60"
          >
            {sending
              ? "Starting…"
              : chosen.length === 1
                ? `Publish to ${detail.platforms.find((p) => p.name === chosen[0])?.label}`
                : "Publish"}
          </button>
        </div>
        <p className="text-right text-xs text-slate-500 dark:text-slate-400">
          Publishes now. The upload runs in the background, and you can follow it on the Publish page.
        </p>
      </div>
    </form>
  );
}
