import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listRuns, cancelRun, ApiError } from "../api";
import type { Job } from "../types";

export default function RunsPage() {
  const [runs, setRuns] = useState<Job[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    listRuns()
      .then(setRuns)
      .catch((e: ApiError) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  const handleCancel = async (id: string, topic: string) => {
    if (!window.confirm(`Cancel run "${topic}"?`)) return;
    try {
      await cancelRun(id);
      setRuns((prev) => prev.map((r) => (r.id === id ? { ...r, status: "cancelled" } : r)));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const handleDelete = async (id: string, topic: string) => {
    if (!window.confirm(`Delete run "${topic}" and its output files? This cannot be undone.`)) return;
    try {
      await cancelRun(id, { purgeFiles: true });
      setRuns((prev) => prev.filter((r) => r.id !== id));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (loading) return <p>Loading…</p>;

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h1>Runs</h1>
        <Link to="/runs/new">
          <button>New Run</button>
        </Link>
      </div>
      {error && <div className="panel" style={{ color: "var(--err)" }}>{error}</div>}
      <div className="panel">
        <input
          placeholder="Filter runs..."
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          style={{ marginBottom: "0.5rem", width: "100%" }}
        />
        <table>
          <thead>
            <tr>
              <th>Topic</th>
              <th>Pipeline</th>
              <th>Status</th>
              <th>Stage</th>
              <th>Created</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {runs
              .filter((r) =>
                !filter ||
                r.topic.toLowerCase().includes(filter.toLowerCase()) ||
                r.type.toLowerCase().includes(filter.toLowerCase()) ||
                r.status.toLowerCase().includes(filter.toLowerCase()) ||
                (r.current_stage || "").toLowerCase().includes(filter.toLowerCase())
              )
              .map((r) => (
                <tr key={r.id}>
                  <td>
                    <Link to={`/runs/${r.id}`}>{r.topic}</Link>
                  </td>
                  <td>{r.type}</td>
                  <td>
                    <span className={`badge ${r.status}`}>{r.status}</span>
                  </td>
                  <td>{r.current_stage || "—"}</td>
                  <td>{new Date(r.created_at).toLocaleString()}</td>
                  <td>
                    <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                      {["queued", "running"].includes(r.status) && (
                        <button
                          className="secondary"
                          onClick={() => handleCancel(r.id, r.topic)}
                        >
                          Cancel
                        </button>
                      )}
                      {!["queued", "running"].includes(r.status) && (
                        <button
                          className="secondary"
                          style={{ color: "var(--err)" }}
                          onClick={() => handleDelete(r.id, r.topic)}
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            {runs.filter((r) =>
              !filter ||
              r.topic.toLowerCase().includes(filter.toLowerCase()) ||
              r.type.toLowerCase().includes(filter.toLowerCase()) ||
              r.status.toLowerCase().includes(filter.toLowerCase()) ||
              (r.current_stage || "").toLowerCase().includes(filter.toLowerCase())
            ).length === 0 && (
              <tr>
                <td colSpan={5} style={{ color: "var(--muted)" }}>
                  No runs found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}