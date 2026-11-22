"use client";

import { Fragment, useState } from "react";
import type { CrewAgent, PipelineOverview, CrewTask, NodeKind, PipelineNode } from "@/lib/pipeline";

const ICONS: Record<string, string> = {
  brief: "📝",
  research: "🔎",
  script: "✍️",
  storyboard: "🎬",
  packaging: "📦",
  review: "👤",
  voiceover: "🎙️",
  video: "🎞️",
  outputs: "📁",
};

const ACCENT: Record<NodeKind, string> = {
  input: "border-l-emerald-500",
  agent: "border-l-red-500",
  human: "border-l-amber-500",
  service: "border-l-sky-500",
  output: "border-l-emerald-500",
};

const KIND_LABEL: Record<NodeKind, string> = {
  input: "Input",
  agent: "AI agent",
  human: "You",
  service: "Service",
  output: "Output",
};

const KIND_TAG: Record<NodeKind, string> = {
  input: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
  agent: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300",
  human: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  service: "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300",
  output: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300",
};

/** What a step hands to the next one, shown on the arrow between them. */
const FLOWS: Record<string, string> = {
  brief: "topic · audience · length · specifics",
  research: "research brief",
  script: "narration script",
  storyboard: "storyboard (scenes)",
  packaging: "title, description, tags",
  review: "your decision",
  voiceover: "narration audio",
  video: "final.mp4",
};

function Tag({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return (
    <span className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${className}`}>{children}</span>
  );
}

/** A data item that moves between steps: a brief field (blue) or an earlier step's output (violet). */
function DataChip({ name, kind, title }: { name: string; kind: "brief" | "step"; title?: string }) {
  return (
    <span
      title={title}
      className={`inline-block rounded-full px-2 py-0.5 font-mono text-[11px] ${
        kind === "brief"
          ? "bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300"
          : "bg-violet-100 text-violet-800 dark:bg-violet-950 dark:text-violet-300"
      }`}
    >
      {name}
    </span>
  );
}

/** Renders text with {placeholders} as chips so you can see where data is injected. */
function WithChips({ text, overview }: { text: string; overview: PipelineOverview }) {
  return (
    <>
      {text.split(/(\{\w+\})/).map((part, i) => {
        const match = part.match(/^\{(\w+)\}$/);
        if (!match) return <Fragment key={i}>{part}</Fragment>;
        const name = match[1];
        const isStep = name in overview.step_outputs;
        return (
          <DataChip
            key={i}
            name={name}
            kind={isStep ? "step" : "brief"}
            title={isStep ? overview.step_outputs[name] : overview.brief_fields[name]}
          />
        );
      })}
    </>
  );
}

/** " - " between words marks a bullet; a paragraph may start with one. */
function splitBullets(paragraph: string): { intro: string; bullets: string[] } {
  const startsWithBullet = paragraph.startsWith("- ");
  const parts = (startsWithBullet ? paragraph.slice(2) : paragraph).split(
    /\s+-\s+(?=[A-Za-z0-9"'{(])/,
  );
  return startsWithBullet
    ? { intro: "", bullets: parts }
    : { intro: parts[0], bullets: parts.slice(1) };
}

/** The YAML folds bullet lists into one line; split them back into a readable list. */
function Description({ text, overview }: { text: string; overview: PipelineOverview }) {
  // YAML's folded style turns a blank line into a single newline, so each line is a paragraph.
  const paragraphs = text
    .split(/\n+/)
    .map((p) => p.trim())
    .filter(Boolean);
  return (
    <div className="space-y-3 text-sm">
      {paragraphs.map((p, i) => {
        const { intro, bullets } = splitBullets(p);
        return (
          <div key={i}>
            {intro && (
              <p className="leading-relaxed">
                <WithChips text={intro} overview={overview} />
              </p>
            )}
            {bullets.length > 0 && (
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {bullets.map((b, j) => (
                  <li key={j}>
                    <WithChips text={b} overview={overview} />
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-2">
      <h3 className="text-xs font-semibold tracking-wide text-slate-500 uppercase dark:text-slate-400">
        {title}
      </h3>
      {children}
    </section>
  );
}

function who(node: PipelineNode, agents: Map<string, CrewAgent>): string {
  if (node.kind === "agent") return agents.get(node.agent ?? "")?.role ?? "Agent";
  if (node.kind === "service") return node.tool ?? "Service";
  if (node.kind === "human") return "You decide";
  return KIND_LABEL[node.kind];
}

export default function PipelineMap({ overview }: { overview: PipelineOverview }) {
  const agents = new Map(overview.agents.map((a) => [a.key, a]));
  const tasks = new Map(overview.tasks.map((t) => [t.key, t]));
  const [selected, setSelected] = useState(overview.pipeline[1]?.key ?? overview.pipeline[0].key);
  const node = overview.pipeline.find((n) => n.key === selected) ?? overview.pipeline[0];
  const agent = node.agent ? agents.get(node.agent) : undefined;
  const task: CrewTask | undefined = node.task ? tasks.get(node.task) : undefined;
  const agentSteps = overview.pipeline.filter((n) => n.kind === "agent").length;
  const otherSteps = overview.pipeline.filter((n) => ["human", "service"].includes(n.kind)).length;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Tag className="bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300">
          {overview.agents.length} agents
        </Tag>
        <Tag className="bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
          {agentSteps} AI steps + {otherSteps} more
        </Tag>
        <span className="text-slate-500 dark:text-slate-400">
          Model: {overview.llm.label} · <span className="font-mono">{overview.llm.model}</span>
        </span>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)] lg:items-start">
        {/* The pipeline, top to bottom */}
        <ol aria-label="Pipeline" className="space-y-0">
          {overview.pipeline.map((n, i) => {
            const active = n.key === selected;
            const reads = n.task ? tasks.get(n.task) : undefined;
            return (
              <li key={n.key}>
                <button
                  type="button"
                  onClick={() => setSelected(n.key)}
                  aria-pressed={active}
                  className={`w-full rounded-lg border border-l-4 bg-white p-3 text-left transition-shadow hover:shadow-md dark:bg-slate-900 ${
                    ACCENT[n.kind]
                  } ${n.optional ? "border-dashed" : ""} ${
                    active
                      ? "border-slate-400 shadow-md ring-2 ring-red-500 dark:border-slate-500"
                      : "border-slate-200 dark:border-slate-800"
                  }`}
                >
                  <div className="flex items-start gap-3">
                    <span className="text-2xl leading-none" aria-hidden="true">
                      {ICONS[n.key]}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold">{n.label}</span>
                        {n.optional && (
                          <Tag className="bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                            optional
                          </Tag>
                        )}
                      </div>
                      <div className="text-xs text-slate-500 dark:text-slate-400">
                        {who(n, agents)}
                      </div>
                      {reads && reads.receives_steps.length > 0 && (
                        <div className="mt-1.5 flex flex-wrap items-center gap-1">
                          <span className="text-[11px] text-slate-400">reads</span>
                          {reads.receives_steps.map((s) => (
                            <DataChip key={s} name={s} kind="step" />
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </button>

                {i < overview.pipeline.length - 1 && (
                  <div
                    className="flex items-center gap-2 py-1 pl-6 text-[11px] text-slate-400"
                    aria-hidden="true"
                  >
                    <span className="flex flex-col items-center leading-none">
                      <span className="h-3 w-px bg-slate-300 dark:bg-slate-600" />
                      <span>▾</span>
                    </span>
                    <span>{FLOWS[n.key]}</span>
                  </div>
                )}
              </li>
            );
          })}
        </ol>

        {/* Details of the selected step */}
        <article
          aria-label="Step details"
          className="space-y-5 rounded-lg border border-slate-200 bg-white p-5 lg:sticky lg:top-4 dark:border-slate-800 dark:bg-slate-900"
        >
          <header className="flex flex-wrap items-center gap-3">
            <span className="text-3xl" aria-hidden="true">
              {ICONS[node.key]}
            </span>
            <div>
              <h2 className="text-lg font-semibold">{node.label}</h2>
              <div className="mt-0.5 flex flex-wrap items-center gap-2">
                <Tag className={KIND_TAG[node.kind]}>{KIND_LABEL[node.kind]}</Tag>
                {node.optional && (
                  <Tag className="bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                    optional step
                  </Tag>
                )}
              </div>
            </div>
          </header>

          {node.kind === "agent" && agent && task && (
            <>
              <Section title="The agent">
                <div className="space-y-2 rounded-md bg-slate-50 p-3 text-sm dark:bg-slate-800/60">
                  <p className="font-semibold">{agent.role}</p>
                  <p>
                    <span className="text-slate-500 dark:text-slate-400">Goal: </span>
                    <WithChips text={agent.goal} overview={overview} />
                  </p>
                  <p>
                    <span className="text-slate-500 dark:text-slate-400">Backstory: </span>
                    {agent.backstory}
                  </p>
                </div>
              </Section>

              <Section title="Its task">
                <p className="font-mono text-xs text-slate-500 dark:text-slate-400">{task.key}</p>
                <Description text={task.description} overview={overview} />
              </Section>

              <Section title="Expected output">
                <p className="text-sm">
                  <WithChips text={task.expected_output} overview={overview} />
                </p>
                {task.structured_output && (
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Returned as structured data (scenes with narration, on-screen text, visual
                    direction, footage keywords and duration), so the voiceover and video steps can
                    read it.
                  </p>
                )}
              </Section>

              <Section title="Data in and out">
                <div className="space-y-2 text-sm">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="w-20 text-slate-500 dark:text-slate-400">Receives</span>
                    {task.receives_brief.map((b) => (
                      <DataChip key={b} name={b} kind="brief" title={overview.brief_fields[b]} />
                    ))}
                    {task.receives_steps.map((s) => (
                      <DataChip key={s} name={s} kind="step" title={overview.step_outputs[s]} />
                    ))}
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="w-20 text-slate-500 dark:text-slate-400">Produces</span>
                    {task.produces && (
                      <DataChip name={task.produces} kind="step" title={node.produces} />
                    )}
                    <span className="text-slate-500 dark:text-slate-400">{node.produces}</span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    <DataChip name="blue" kind="brief" /> comes from your brief.{" "}
                    <DataChip name="violet" kind="step" /> is the saved output of an earlier step.
                    Each output is saved when its step finishes, so a failed job resumes without
                    redoing it.
                  </p>
                </div>
              </Section>
            </>
          )}

          {node.kind !== "agent" && (
            <>
              {node.summary && <p className="text-sm leading-relaxed">{node.summary}</p>}

              {node.fields && (
                <Section title="Fields">
                  <dl className="space-y-1.5 text-sm">
                    {node.fields.map((f) => (
                      <div key={f.name} className="flex flex-wrap items-baseline gap-2">
                        <dt>
                          <DataChip name={f.name} kind="brief" />
                        </dt>
                        <dd className="text-slate-600 dark:text-slate-300">{f.meaning}</dd>
                      </div>
                    ))}
                  </dl>
                </Section>
              )}

              {node.settings && (
                <Section title={node.tool ? `${node.tool} settings` : "Settings"}>
                  <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
                    {Object.entries(node.settings).map(([k, v]) => (
                      <Fragment key={k}>
                        <dt className="text-slate-500 dark:text-slate-400">{k}</dt>
                        <dd className="font-mono text-xs break-all">{v}</dd>
                      </Fragment>
                    ))}
                  </dl>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Set in the backend&apos;s <code className="font-mono">.env</code>. Keys are never
                    shown here.
                  </p>
                </Section>
              )}

              {node.files && (
                <Section title="Files">
                  <ul className="space-y-1 font-mono text-xs">
                    {node.files.map((f) => (
                      <li key={f}>{f}</li>
                    ))}
                  </ul>
                </Section>
              )}
            </>
          )}
        </article>
      </div>

      {/* The crew as a roster */}
      <section aria-label="The crew" className="space-y-3">
        <h2 className="text-lg font-semibold">The crew</h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {overview.agents.map((a) => {
            const step = overview.pipeline.find((n) => n.agent === a.key);
            return (
              <div
                key={a.key}
                className="space-y-2 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
              >
                <div className="flex items-center gap-3">
                  <span className="text-2xl" aria-hidden="true">
                    {step ? ICONS[step.key] : "🤖"}
                  </span>
                  <h3 className="font-semibold">{a.role}</h3>
                </div>
                <p className="line-clamp-3 text-sm text-slate-600 dark:text-slate-300">
                  <WithChips text={a.goal} overview={overview} />
                </p>
                {step && (
                  <button
                    type="button"
                    onClick={() => {
                      setSelected(step.key);
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                    className="rounded-full border border-slate-300 px-3 py-1 text-xs hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
                  >
                    Task: {step.label} →
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
