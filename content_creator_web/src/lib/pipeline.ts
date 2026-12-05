/** Shapes returned by GET /pipeline: the agents, their tasks and the whole pipeline. */

export interface CrewAgent {
  key: string;
  role: string;
  goal: string;
  backstory: string;
  tasks: string[];
}

export interface CrewTask {
  key: string;
  step: string | null;
  agent: string | null;
  description: string;
  expected_output: string;
  receives_brief: string[];
  receives_steps: string[];
  produces: string | null;
  structured_output: boolean;
}

export type NodeKind = "input" | "agent" | "human" | "service" | "output";

export interface PipelineNode {
  key: string;
  kind: NodeKind;
  label: string;
  optional?: boolean;
  summary?: string;
  agent?: string;
  task?: string;
  /** Agents that work at the same time inside this step (the research team). */
  team?: { agent: string; task: string }[];
  /** Steps with the same value run at the same time. */
  parallel?: string;
  produces?: string;
  tool?: string;
  settings?: Record<string, string>;
  fields?: { name: string; meaning: string }[];
  files?: string[];
}

export interface PipelineOverview {
  llm: { provider: string; label: string; model: string };
  agents: CrewAgent[];
  tasks: CrewTask[];
  pipeline: PipelineNode[];
  brief_fields: Record<string, string>;
  step_outputs: Record<string, string>;
  /** Where each kind of step is configured, relative to the backend folder. */
  config_files?: { agents: string; tasks: string; pipeline: string };
  /** Set when pipeline.yaml has a mistake; the page shows defaults until it is fixed. */
  settings_error?: string | null;
}
