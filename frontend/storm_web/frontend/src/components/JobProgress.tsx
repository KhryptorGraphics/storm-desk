import type { Job, JobEvent } from "../types";

interface Props {
  job: Job;
  events: JobEvent[];
}

export default function JobProgress({ job, events }: Props) {
  const pct = job.progress_pct;
  return (
    <div className="panel">
      <h3>Progress</h3>
      <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.5rem" }}>
        <div style={{ flex: 1, height: "8px", background: "var(--border)", borderRadius: "4px", overflow: "hidden" }}>
          <div style={{ width: `${pct}%`, height: "100%", background: "var(--accent)", transition: "width 0.3s" }} />
        </div>
        <span style={{ color: "var(--muted)", fontSize: "0.85rem" }}>{pct}%</span>
      </div>
      <p style={{ color: "var(--muted)" }}>
        Current stage: <strong style={{ color: "var(--text)" }}>{job.current_stage || "—"}</strong>
      </p>
      <div style={{ marginTop: "0.75rem", maxHeight: "300px", overflowY: "auto" }}>
        {events.slice(-30).map((e, i) => (
          <div key={i} style={{ padding: "0.25rem 0", borderBottom: "1px solid var(--border)", fontSize: "0.85rem" }}>
            <span style={{ color: "var(--muted)" }}>[{e.stage}]</span> {e.message}
          </div>
        ))}
        {events.length === 0 && <p style={{ color: "var(--muted)" }}>Waiting for events…</p>}
      </div>
    </div>
  );
}