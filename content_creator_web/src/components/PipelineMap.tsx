"use client";

import { Fragment, useState } from "react";
import type { CrewAgent, PipelineOverview, CrewTask, NodeKind, PipelineNode } from "@/lib/pipeline";

const ICONS: Record<string, string> = {
  brief: "📝",
  plan: "🧭",
  research: "🔎",
  factcheck: "✅",
  script: "✍️",
  storyboard: "🎬",
  packaging: "📦",
  thumbnail: "🖼️",
  crosscheck: "🧐",
  review: "👤",
  voiceover: "🎙️",
  audio_review: "🎧",
  visuals: "🎨",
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
  plan: "who researches what",
  research: "research brief",
  factcheck: "checked research brief",
  script: "narration script",
  storyboard: "storyboard (scenes)",
  packaging: "title, description, tags",
  thumbnail: "thumbnail concept",
  crosscheck: "reviewed package",
  review: "your decision",
  voiceover: "narration audio",
  audio_review: "your decision",
  visuals: "a picture or clip per scene",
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


/** A crew is a run of consecutive steps done by the same kind of worker. */
interface Group {
  id: string;
  crewKind?: "agent" | "service";
  crewNumber?: number;
  nodes: PipelineNode[];
}

function buildGroups(pipeline: PipelineNode[]): { groups: Group[]; numbers: Map<string, number> } {
  const groups: Group[] = [];
  const numbers = new Map<string, number>();
  let crews = 0;
  let task = 0;
  for (const [i, node] of pipeline.entries()) {
    // A pause for you between two production steps (the audio review) stays inside that group.
    const insideProduction =
      node.kind === "human" &&
      pipeline[i - 1]?.kind === "service" &&
      pipeline[i + 1]?.kind === "service";
    const crewKind =
      node.kind === "agent"
        ? "agent"
        : node.kind === "service" || insideProduction
          ? "service"
          : undefined;
    if (crewKind && node.kind !== "human") numbers.set(node.key, ++task);
    const last = groups[groups.length - 1];
    if (crewKind && last?.crewKind === crewKind) {
      last.nodes.push(node);
    } else if (crewKind) {
      groups.push({ id: `crew-${++crews}`, crewKind, crewNumber: crews, nodes: [node] });
    } else {
      groups.push({ id: node.key, nodes: [node] });
    }
  }
  return { groups, numbers };
}

/** Consecutive steps that run at the same time share a column; every other step is a column of one. */
function toColumns(nodes: PipelineNode[]): PipelineNode[][] {
  const columns: PipelineNode[][] = [];
  for (const n of nodes) {
    const last = columns[columns.length - 1];
    if (n.parallel && last && last[0].parallel === n.parallel) last.push(n);
    else columns.push([n]);
  }
  return columns;
}

const CREW_TEXT = {
  agent: {
    title: "Content crew",
    subtitle:
      "AI agents (Claude) plan, research, write, make and review the content. Steps stacked in a column run at the same time.",
  },
  service: {
    title: "Production steps",
    subtitle:
      "Turns the approved script into audio, then video. Plain code and tools, not AI agents.",
  },
};

function Connector({ label }: { label?: string }) {
  return (
    <div
      className="flex w-24 shrink-0 flex-col items-center justify-center gap-1 self-center px-1 text-center text-[10px] leading-tight text-slate-400"
      aria-hidden="true"
    >
      <span className="text-lg leading-none">→</span>
      <span>{label}</span>
    </div>
  );
}

function NodeCard({
  node,
  number,
  active,
  onSelect,
  roleText,
  reads,
  team = [],
}: {
  node: PipelineNode;
  number?: number;
  active: boolean;
  onSelect: () => void;
  roleText: string;
  reads: string[];
  team?: string[];
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={active}
      className={`w-full rounded-lg border border-l-4 bg-white p-3 text-left transition-shadow hover:shadow-md dark:bg-slate-900 ${
        ACCENT[node.kind]
      } ${node.optional ? "border-dashed" : ""} ${
        active
          ? "border-slate-400 shadow-md ring-2 ring-red-500 dark:border-slate-500"
          : "border-slate-200 dark:border-slate-800"
      }`}
    >
      <div className="flex items-start gap-3">
        <span className="text-2xl leading-none" aria-hidden="true">
          {ICONS[node.key]}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            {number !== undefined && (
              <span
                className="flex h-5 w-5 items-center justify-center rounded-full bg-slate-200 text-[11px] font-bold text-slate-700 dark:bg-slate-700 dark:text-slate-200"
                title={`Task ${number}`}
              >
                {number}
              </span>
            )}
            <span className="text-sm font-semibold">{node.label}</span>
            {node.optional && (
              <Tag className="bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                optional
              </Tag>
            )}
          </div>
          <div className="text-xs text-slate-500 dark:text-slate-400">{roleText}</div>
          {team.length > 0 && (
            <div className="mt-1.5 text-[11px] text-slate-500 dark:text-slate-400">
              with {team.join(", ")}, at the same time
            </div>
          )}
          {reads.length > 0 && (
            <div className="mt-1.5 flex flex-wrap items-center gap-1">
              <span className="text-[11px] text-slate-400">reads</span>
              {reads.map((s) => (
                <DataChip key={s} name={s} kind="step" />
              ))}
            </div>
          )}
        </div>
      </div>
    </button>
  );
}

export default function PipelineMap({ overview }: { overview: PipelineOverview }) {
  const agents = new Map(overview.agents.map((a) => [a.key, a]));
  const tasks = new Map(overview.tasks.map((t) => [t.key, t]));
  const [selected, setSelected] = useState(overview.pipeline[1]?.key ?? overview.pipeline[0].key);
  const node = overview.pipeline.find((n) => n.key === selected) ?? overview.pipeline[0];
  const agent = node.agent ? agents.get(node.agent) : undefined;
  const task: CrewTask | undefined = node.task ? tasks.get(node.task) : undefined;
  const { groups, numbers } = buildGroups(overview.pipeline);
  const crewCount = groups.filter((g) => g.crewKind === "agent").length;
  const productionSteps = groups
    .filter((g) => g.crewKind === "service")
    .reduce((total, g) => total + g.nodes.filter((n) => n.kind === "service").length, 0);

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Tag className="bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900">
          {crewCount} {crewCount === 1 ? "crew" : "crews"}
        </Tag>
        <Tag className="bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300">
          {overview.agents.length} AI agents
        </Tag>
        {productionSteps > 0 && (
          <Tag className="bg-sky-100 text-sky-800 dark:bg-sky-950 dark:text-sky-300">
            {productionSteps} production steps
          </Tag>
        )}
        <Tag className="bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
          in order, some at the same time
        </Tag>
        <span className="text-slate-500 dark:text-slate-400">
          Model: {overview.llm.label} · <span className="font-mono">{overview.llm.model}</span>
        </span>
      </div>

      <div className="space-y-6">
        {/* The pipeline, left to right: two crews with a hand-off between them */}
        <div aria-label="Pipeline" className="overflow-x-auto pb-3">
          <div className="flex w-max items-stretch">
          {groups.map((g, gi) => {
            const lastNode = g.nodes[g.nodes.length - 1];
            const connector =
              gi < groups.length - 1 ? <Connector label={FLOWS[lastNode.key]} /> : null;

            const card = (n: PipelineNode) => (
              <div className="w-44 shrink-0">
                <NodeCard
                  node={n}
                  number={numbers.get(n.key)}
                  active={n.key === selected}
                  onSelect={() => setSelected(n.key)}
                  roleText={who(n, agents)}
                  reads={n.task ? (tasks.get(n.task)?.receives_steps ?? []) : []}
                  team={(n.team ?? []).slice(1).map((m) => agents.get(m.agent)?.role ?? m.agent)}
                />
              </div>
            );

            if (!g.crewKind) {
              return (
                <Fragment key={g.id}>
                  <div className="flex items-center">{card(g.nodes[0])}</div>
                  {connector}
                </Fragment>
              );
            }

            const text = CREW_TEXT[g.crewKind];
            return (
              <Fragment key={g.id}>
                <section
                  aria-label={
                    g.crewKind === "agent" ? `Crew ${g.crewNumber}: ${text.title}` : text.title
                  }
                  className="rounded-xl border border-slate-200 bg-slate-100/70 p-3 dark:border-slate-800 dark:bg-slate-900/50"
                >
                  {/* w-0 min-w-full: the header is as wide as the cards below it, never wider */}
                  <header className="mb-3 w-0 min-w-full space-y-1.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <Tag className="bg-slate-800 text-white dark:bg-slate-200 dark:text-slate-900">
                        {g.crewKind === "agent" ? `CREW ${g.crewNumber}` : "CODE"}
                      </Tag>
                      <h2 className="text-sm font-semibold">{text.title}</h2>
                      <span className="text-[11px] text-slate-500 dark:text-slate-400">
                        {g.nodes.filter((n) => n.kind !== "human").length}{" "}
                        {g.crewKind === "agent" ? "tasks" : "steps"}
                        {g.nodes.some((n) => n.kind === "human") ? " and a pause for you" : ""}
                        {g.crewKind === "agent" ? ", in order, some at the same time" : ", in order"}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 dark:text-slate-400">{text.subtitle}</p>
                  </header>
                  <ol className="flex items-stretch">
                    {toColumns(g.nodes).map((column, i, columns) => (
                      <li key={column[0].key} className="flex items-stretch">
                        {column.length > 1 ? (
                          <div
                            className="flex flex-col gap-2 rounded-lg border border-dashed border-slate-400 p-2 dark:border-slate-600"
                            aria-label="These steps run at the same time"
                          >
                            <span className="text-center text-[10px] font-medium tracking-wide text-slate-500 uppercase dark:text-slate-400">
                              at the same time
                            </span>
                            {column.map((n) => (
                              <Fragment key={n.key}>{card(n)}</Fragment>
                            ))}
                          </div>
                        ) : (
                          card(column[0])
                        )}
                        {i < columns.length - 1 && (
                          <Connector
                            label={
                              column.length > 1
                                ? "scenes · title, tags · thumbnail"
                                : FLOWS[column[0].key]
                            }
                          />
                        )}
                      </li>
                    ))}
                  </ol>
                </section>
                {connector}
              </Fragment>
            );
          })}
          </div>
        </div>

        {/* A dotted line between the workflow and the details of the selected step */}
        <div
          role="separator"
          className="border-t-2 border-dotted border-slate-300 dark:border-slate-600"
        />

        <article
          aria-label="Step details"
          className="max-w-6xl space-y-5 rounded-lg border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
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
              {node.summary && <p className="text-sm leading-relaxed">{node.summary}</p>}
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
                    This agent is defined in{" "}
                    <code className="font-mono">{overview.config_files?.agents ?? "agents.yaml"}</code>{" "}
                    and its task in{" "}
                    <code className="font-mono">{overview.config_files?.tasks ?? "tasks.yaml"}</code>.
                  </p>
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
                    Edit these in{" "}
                    <code className="font-mono">
                      {overview.config_files?.pipeline ?? "config/pipeline.yaml"}
                    </code>
                    . Changes apply to the next job, with no restart. API keys stay in{" "}
                    <code className="font-mono">.env</code> and are never shown here.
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
    </div>
  );
}
