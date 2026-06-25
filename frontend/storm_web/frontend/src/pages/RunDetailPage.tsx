import { useEffect, useState } from "react";
import { useParams, Link, useNavigate } from "react-router-dom";
import { getRun, getRunConfig, cancelRun, subscribeEvents, ApiError } from "../api";
import type { Job, JobEvent, RunConfigView } from "../types";
import JobProgress from "../components/JobProgress";
import LogsPanel from "../components/LogsPanel";
import CostormChat from "../components/CostormChat";
import ArticleView from "../components/ArticleView";
import MindMap from "../components/MindMap";
import ExpertsPanel from "../components/ExpertsPanel";
import KbSummaryPanel from "../components/KbSummaryPanel";
import DocumentUpload from "../components/DocumentUpload";
import ArtifactsPanel from "../components/ArtifactsPanel";
export default function RunDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [job, setJob] = useState<Job | null>(null);
  const [config, setConfig] = useState<RunConfigView | null>(null);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    getRun(id)
      .then((j) => {
        setJob(j);
        setEvents(j.events);
      })
      .catch((e: ApiError) => setError(e.message));
    getRunConfig(id).then(setConfig).catch(() => {});

    const unsub = subscribeEvents(id, (ev) => {
      setEvents((prev) => [...prev, ev]);
      // refresh job snapshot when events arrive
      getRun(id).then(setJob).catch(() => {});
    });

    return unsub;
  }, [id]);

  if (error) return <div className="panel" style={{ color: "var(--err)" }}>{error}</div>;
  if (!job) return <p>Loading…</p>;

  const isCostorm = job.type === "costorm";

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h1>{job.topic}</h1>
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <span className={`badge ${job.status}`}>{job.status}</span>
          {["queued", "running"].includes(job.status) && (
            <button
              className="secondary"
              onClick={() => cancelRun(id!).then(() => getRun(id!).then(setJob))}
            >
              Cancel
            </button>
          )}
          <button
            className="secondary"
            onClick={() => navigate("/runs/new", { state: { cloneConfig: config } })}
            title="Start a new run with the same configuration"
          >
            Clone
          </button>
          <Link to="/runs">
            <button className="secondary">Back</button>
          </Link>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: isCostorm ? "1fr 1fr" : "1fr", gap: "1.5rem" }}>
        <div>
          <JobProgress job={job} events={events} />
          {config && (
            <div className="panel">
              <h3>Config</h3>
              <pre style={{ fontSize: "0.8rem", overflow: "auto" }}>
                {JSON.stringify(
                  {
                    pipeline: config.pipeline,
                    retriever: config.retriever,
                    lm_provider: config.lm_provider,
                    lm_models: config.lm_models,
                    secrets: config.secrets,
                    params: config.params,
                  },
                  null,
                  2,
                )}
              </pre>
            </div>
          )}
        </div>

        <div>
          {isCostorm && <CostormChat jobId={id!} />}
          {isCostorm && <ExpertsPanel jobId={id!} />}
          {isCostorm && <KbSummaryPanel jobId={id!} />}
          {isCostorm && <MindMap jobId={id!} />}
          {config?.retriever === "vector" && <DocumentUpload jobId={id!} />}
          <LogsPanel jobId={id!} />
          <ArticleView jobId={id!} />
          <ArtifactsPanel jobId={id!} />
        </div>
      </div>

      {/* Delete run — terminal jobs only. The button is disabled while the
          job is queued/running (those must be Cancelled first). */}
      <div style={{ marginTop: "1.5rem", display: "flex", justifyContent: "flex-end" }}>
        <button
          className="secondary"
          style={{ color: "var(--err)" }}
          disabled={["queued", "running"].includes(job.status)}
          onClick={async () => {
            if (!id || !job) return;
            if (!window.confirm(`Delete run "${job.topic}" and its output files? This cannot be undone.`)) return;
            try {
              await cancelRun(id, { purgeFiles: true });
              navigate("/runs");
            } catch (e) {
              setError((e as Error).message);
            }
          }}
        >
          Delete run
        </button>
      </div>
    </div>
  );
}