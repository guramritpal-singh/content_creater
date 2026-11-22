"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { fileUrl } from "@/lib/files";

interface LogPage {
  lines: string[];
  next_offset: number;
  size: number;
}

const FIRST_LOAD_LINES = 300;
const MAX_LINES = 5000;
const POLL_MS = 2500;
const LEVEL = /^\d{4}-\d{2}-\d{2} [\d:]+ (DEBUG|INFO|WARNING|ERROR|CRITICAL)\b/;

type Level = "DEBUG" | "INFO" | "WARNING" | "ERROR" | "CRITICAL";

const COLOR: Record<Level, string> = {
  DEBUG: "text-slate-400",
  INFO: "",
  WARNING: "text-amber-700 dark:text-amber-300",
  ERROR: "text-red-700 dark:text-red-300",
  CRITICAL: "text-red-700 dark:text-red-300",
};

/** Attach each line to its level; a traceback's lines inherit the level of the line before them. */
function classify(lines: string[]): { text: string; level: Level }[] {
  let level: Level = "INFO";
  return lines.map((text) => {
    const match = text.match(LEVEL);
    if (match) level = match[1] as Level;
    return { text, level };
  });
}

/** The job's log. Loads when opened and follows along while the job is running. */
export default function JobLogs({
  jobId,
  active,
  failed,
}: {
  jobId: string;
  active: boolean;
  failed: boolean;
}) {
  const [open, setOpen] = useState(failed); // a failed job opens straight to the log
  const [lines, setLines] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [problemsOnly, setProblemsOnly] = useState(false);
  const offset = useRef<number | null>(null); // null until the first load
  const box = useRef<HTMLDivElement>(null);
  const following = useRef(true); // stay at the bottom unless the reader scrolled up

  const load = useCallback(async () => {
    try {
      const first = offset.current === null;
      const query = first ? `tail=${FIRST_LOAD_LINES}` : `offset=${offset.current}`;
      const res = await fetch(`/api/jobs/${encodeURIComponent(jobId)}/logs?${query}`, {
        cache: "no-store",
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const page = (await res.json()) as LogPage;
      offset.current = page.next_offset;
      setError(null);
      setLoaded(true);
      if (first) setLines(page.lines);
      else if (page.lines.length > 0) setLines((prev) => [...prev, ...page.lines].slice(-MAX_LINES));
    } catch {
      setError("Could not load the log right now.");
    }
  }, [jobId]);

  // Load when opened. While the job runs keep polling; when it stops, the effect runs once more
  // so the final lines are picked up.
  useEffect(() => {
    if (!open) return;
    const initial = setTimeout(() => void load(), 0);
    const timer = active ? setInterval(() => void load(), POLL_MS) : undefined;
    return () => {
      clearTimeout(initial);
      if (timer) clearInterval(timer);
    };
  }, [open, active, load]);

  useEffect(() => {
    const element = box.current;
    if (element && following.current) element.scrollTop = element.scrollHeight;
  }, [lines, problemsOnly, open]);

  const shown = useMemo(() => {
    const all = classify(lines);
    return problemsOnly
      ? all.filter((l) => l.level === "WARNING" || l.level === "ERROR" || l.level === "CRITICAL")
      : all;
  }, [lines, problemsOnly]);

  return (
    <details
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
      className="group rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900"
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-4 py-3 font-semibold [&::-webkit-details-marker]:hidden">
        <span>
          Logs
          {active && open && (
            <span className="ml-2 animate-pulse text-xs font-normal text-blue-600 dark:text-blue-300">
              following
            </span>
          )}
        </span>
        <span
          aria-hidden="true"
          className="text-slate-400 transition-transform group-open:rotate-90"
        >
          ▸
        </span>
      </summary>

      <div className="space-y-2 border-t border-slate-200 p-3 dark:border-slate-800">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={problemsOnly}
              onChange={(e) => setProblemsOnly(e.target.checked)}
            />
            Warnings and errors only
          </label>
          <span className="flex items-center gap-3 text-slate-500 dark:text-slate-400">
            <span>
              {shown.length} {shown.length === 1 ? "line" : "lines"}
            </span>
            <a
              href={fileUrl(jobId, "job.log", true)}
              className="text-red-700 hover:underline dark:text-red-300"
            >
              Download job.log
            </a>
          </span>
        </div>

        {error && (
          <p role="alert" className="text-xs text-amber-700 dark:text-amber-300">
            {error}
          </p>
        )}

        <div
          ref={box}
          role="log"
          aria-label="Job log"
          onScroll={(event) => {
            const el = event.currentTarget;
            following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
          }}
          className="max-h-96 min-h-24 overflow-auto rounded-md bg-slate-50 p-3 font-mono text-[11px] leading-relaxed dark:bg-slate-950"
        >
          {shown.length === 0 ? (
            <p className="text-slate-500 dark:text-slate-400">
              {!loaded
                ? error
                  ? "The log could not be loaded."
                  : "Loading the log…"
                : problemsOnly
                  ? "No warnings or errors."
                  : "Nothing logged yet."}
            </p>
          ) : (
            shown.map((line, i) => (
              <div key={i} className={`break-words whitespace-pre-wrap ${COLOR[line.level]}`}>
                {line.text}
              </div>
            ))
          )}
        </div>
      </div>
    </details>
  );
}
