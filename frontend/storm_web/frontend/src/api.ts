// Thin typed fetch + SSE client for the STORM Web backend.
import type {
  Article,
  Job,
  JobEvent,
  LlmProvider,
  MindMapNode,
  RetrieverProvider,
  RunConfigView,
  ConversationTurn,
} from "./types";

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = await res.json();
    } catch {
      detail = await res.text();
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    super(`API ${status}: ${JSON.stringify(detail)}`);
  }
}

// ---- providers ----
export const getLlmProviders = () =>
  jsonFetch<LlmProvider[]>("/api/providers/llm");
export const getRetrievers = () =>
  jsonFetch<RetrieverProvider[]>("/api/providers/retriever");

// ---- runs ----
export const listRuns = () => jsonFetch<Job[]>("/api/runs");
export const getRun = (id: string) => jsonFetch<Job>(`/api/runs/${id}`);
export const getRunConfig = (id: string) =>
  jsonFetch<RunConfigView>(`/api/runs/${id}/config`);
export const cancelRun = (id: string, opts?: { purgeFiles?: boolean }) => {
  const qs = opts?.purgeFiles ? "?purge_files=true" : "";
  return jsonFetch<{ ok: boolean; cancelled?: boolean; purged?: boolean }>(
    `/api/runs/${id}${qs}`,
    { method: "DELETE" },
  );
};

export const submitRun = (body: Record<string, unknown>) =>
  jsonFetch<{ job_id: string }>("/api/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const stepCoStorm = (
  id: string,
  body: { user_utterance?: string; simulate_user?: boolean; simulate_user_intent?: string }
) =>
  jsonFetch<ConversationTurn>(`/api/runs/${id}/step`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const getConversation = (id: string) =>
  jsonFetch<ConversationTurn[]>(`/api/runs/${id}/conversation`);

export const getExperts = (id: string) =>
  jsonFetch<Array<{ name: string; description: string; expert_role_in_round_table: string }>>(
    `/api/runs/${id}/experts`
  );

export const getKBSummary = (id: string) =>
  jsonFetch<{ summary: string }>(`/api/runs/${id}/knowledge-base/summary`);

export const reorganizeKB = (id: string) =>
  jsonFetch<{ ok: boolean }>(`/api/runs/${id}/knowledge-base/reorganize`, {
    method: "POST",
  });
// ---- documents ----
export const uploadDocuments = async (jobId: string, files: File[]) => {
  const formData = new FormData();
  files.forEach((f) => formData.append("files", f));
  const res = await fetch(`/api/runs/${jobId}/documents`, {
    method: "POST",
    body: formData,
  });
  if (!res.ok) throw new ApiError(res.status, await res.text());
  return res.json();
};

export const listDocuments = (id: string) =>
  jsonFetch<{ files: Array<{ name: string; size: number; mtime: number }> }>(`/api/runs/${id}/documents`);

// ---- artifacts ----
export const listArtifacts = (id: string) =>
  jsonFetch<{ files: Array<{ path: string; size: number; mtime: number }> }>(`/api/runs/${id}/artifacts`);

export const downloadArtifact = (jobId: string, filePath: string) =>
  `/api/runs/${jobId}/artifacts/${filePath}`;

// ---- article / mindmap / report ----
export const getArticle = (id: string) =>
  jsonFetch<Article>(`/api/runs/${id}/article`);
export const getMindMap = (id: string) =>
  jsonFetch<{ root: MindMapNode }>(`/api/runs/${id}/mindmap`);
export const getReport = (id: string) =>
  jsonFetch<{ report: string }>(`/api/runs/${id}/report`);
export const listArticles = () =>
  jsonFetch<Array<{ id: string; topic: string; pipeline: string; updated_at: string }>>(
    "/api/articles",
  );
export const getArticleById = (id: string) =>
  jsonFetch<Article>(`/api/articles/${id}`);

// ---- run log (full event history) ----
export const getRunLog = (id: string) =>
  jsonFetch<JobEvent[]>(`/api/runs/${id}/log`);

// ---- secrets management ----
export type SecretStatus = "set" | "missing";
export const getStoredSecrets = () =>
  jsonFetch<Record<string, SecretStatus>>("/api/secrets/redacted");
export const putSecrets = (values: Record<string, string>) =>
  jsonFetch<{ ok: boolean; saved: string[] }>("/api/secrets", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ values }),
  });
export const deleteSecret = (key: string) =>
  jsonFetch<{ ok: boolean; key: string }>(`/api/secrets/${encodeURIComponent(key)}`, {
    method: "DELETE",
  });

// ---- SSE ----
export function subscribeEvents(
  jobId: string,
  onEvent: (e: JobEvent) => void,
  onClose?: () => void,
): () => void {
  let es: EventSource | null = null;
  let retries = 0;
  const maxRetries = 5;

  const connect = () => {
    es = new EventSource(`/api/runs/${jobId}/events`);
    es.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data) as JobEvent;
        onEvent(data);
      } catch {
        // ignore malformed
      }
    };
    es.onerror = () => {
      es?.close();
      es = null;
      if (retries < maxRetries) {
        retries += 1;
        setTimeout(connect, 1000 * retries);
      } else {
        onClose?.();
      }
    };
  };

  connect();
  return () => es?.close();
}