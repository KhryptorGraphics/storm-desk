import { useState, useEffect } from "react";
import { getExperts } from "../api";

interface Props {
  jobId: string;
}

interface Expert {
  name: string;
  description: string;
  expert_role_in_round_table: string;
}

export default function ExpertsPanel({ jobId }: Props) {
  const [experts, setExperts] = useState<Expert[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getExperts(jobId)
      .then((e) => { setExperts(e); setLoading(false); })
      .catch((e) => { setError(String(e)); setLoading(false); });
  }, [jobId]);

  if (loading) return <div className="panel"><p>Loading experts</p></div>;
  if (error) return <div className="panel"><p style={{ color: "var(--err)" }}>Experts not available.</p></div>;

  return (
    <div className="panel">
      <h3>Experts ({experts.length})</h3>
      {experts.length === 0 ? (
        <p style={{ opacity: 0.6 }}>No experts yet.</p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
          {experts.map((expert, i) => (
            <div key={i} style={{ border: "1px solid var(--border)", borderRadius: "4px", padding: "0.5rem" }}>
              <div style={{ fontWeight: "bold" }}>{expert.name}</div>
              {expert.expert_role_in_round_table && (
                <div className="badge" style={{ fontSize: "0.7rem", marginTop: "0.25rem" }}>
                  {expert.expert_role_in_round_table}
                </div>
              )}
              {expert.description && (
                <div style={{ fontSize: "0.85rem", opacity: 0.7, marginTop: "0.25rem" }}>
                  {expert.description}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
