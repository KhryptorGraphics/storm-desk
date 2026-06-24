import { useEffect, useState } from "react";
import { listArtifacts, downloadArtifact } from "../api";

interface Props {
  jobId: string;
}

export default function ArtifactsPanel({ jobId }: Props) {
  const [files, setFiles] = useState<Array<{ path: string; size: number; mtime: number }>>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    listArtifacts(jobId)
      .then((r) => { setFiles(r.files); setLoading(false); })
      .catch(() => setLoading(false));
  }, [jobId]);

  const formatSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  };

  if (loading) return <div className="panel"><p>Loading artifacts</p></div>;

  return (
    <div className="panel">
      <h3>Artifacts ({files.length})</h3>
      {files.length === 0 ? (
        <p style={{ opacity: 0.6 }}>No artifacts yet.</p>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: "0.25rem" }}>
          {files.map((f, i) => (
            <div key={i} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "0.25rem", border: "1px solid var(--border)", borderRadius: "4px" }}>
              <span style={{ fontSize: "0.85rem" }}>{f.path}</span>
              <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
                <span style={{ fontSize: "0.75rem", opacity: 0.6 }}>{formatSize(f.size)}</span>
                <a href={downloadArtifact(jobId, f.path)} download style={{ fontSize: "0.85rem" }}>Download</a>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
