// Types mirroring the backend Pydantic models + API responses.

export type Pipeline = "storm" | "costorm";
export type JobStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface LlmProvider {
  key: string;
  default_model: string;
  models: string[];
  requires_key: boolean;
  key_field?: string;
  key_env?: string;
}

export interface RetrieverProvider {
  key: string;
  class: string;
  keys: string[];
}

export interface JobEvent {
  ts: string;
  stage: string;
  message: string;
  data?: Record<string, unknown>;
}

export interface Job {
  id: string;
  type: Pipeline;
  status: JobStatus;
  topic: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  current_stage: string;
  progress_pct: number;
  events: JobEvent[];
  result: Record<string, unknown> | null;
  error: string | null;
  output_dir: string;
}

export interface Article {
  topic: string;
  body: string;
  references: ReferenceEntry[];
}

export interface ReferenceEntry {
  index: number;
  url: string;
  title: string;
  description: string;
}

export interface MindMapNode {
  name: string;
  content: number[];
  children: MindMapNode[];
}

export interface Information {
  url: string;
  snippets: string[];
  title: string;
  description: string;
  meta: Record<string, unknown>;
  citation_uuid: string;
}

export interface ConversationTurn {
  role: string;
  role_description: string;
  utterance: string;
  raw_utterance: string;
  utterance_type: string;
  claim_to_make: string;
  queries: string[];
  raw_retrieved_info: Information[];
  cited_info: Record<number, Information> | null;
}

export interface RunConfigView {
  pipeline: string;
  topic: string;
  retriever: string;
  lm_provider: string;
  lm_models: Record<string, string>;
  secrets: Record<string, string>;
  params: Record<string, unknown>;
}