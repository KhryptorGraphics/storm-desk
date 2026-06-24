import { useState, useEffect } from "react";
import { getKBSummary, reorganizeKB, getMindMap } from "../api";

interface Props {
  jobId: string;
  onMindmapRefresh?: () => void;
}

export default function KbSummaryPanel({ jobId, onMindmapRefresh }: Props) {
  const [summary, setSummary] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [reorganizing, setReorganizing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = () => {
    getKBSummary(jobId)
      .then((r) => { setSummary(r.summary); setLoading(false); })
      .catch(() => { setError("Summary not available."); setLoading(false); });
  };

  useEffect(() => {
    refresh();
  }, [jobId]);

  const handleReorganize = async () => {
    setReorganizing(true);
    setError(null);
    try {
      await reorganizeKB(jobId);
      refresh();
      if (onMindmapRefresh) onMindmapRefresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setReorganizing(false);
    }
  };

  if (loading) return <div className="panel"><p>Loading knowledge base summary</p></div>;

  return (
    <div className="panel">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
        <h3>Knowledge Base Summary</h3>
        <button onClick={handleReorganize} disabled={reorganizing} className="secondary">
          {reorganizing ? "Reorganizing" : "Reorganize KB"}
        </button>
      </div>
      {error && <div style={{ color: "var(--err)" }}>{error}</div>}
      <pre style={{ whiteSpace: "pre-wrap", fontSize: "0.85rem", marginTop: "0.5rem" }}>{summary}</pre>
    </div>
  );
}
