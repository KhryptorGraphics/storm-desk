import { useEffect, useState } from "react";
import { getMindMap } from "../api";
import type { MindMapNode } from "../types";

interface Props {
  jobId: string;
}

export default function MindMap({ jobId }: Props) {
  const [root, setRoot] = useState<MindMapNode | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = () => {
    getMindMap(jobId)
      .then((r) => { setRoot(r.root); setLoading(false); })
      .catch(() => { setError("Mind map not available"); setLoading(false); });
  };

  useEffect(() => {
    refresh();
  }, [jobId]);

  if (loading) return <div className="panel"><p>Loading mind map</p></div>;
  if (error || !root) return <div className="panel"><p style={{ opacity: 0.6 }}>{error || "Mind map not available"}</p></div>;

  return (
    <div className="panel">
      <h3>Mind Map</h3>
      <MindMapNodeView node={root} depth={0} />
    </div>
  );
}

function MindMapNodeView({ node, depth }: { node: MindMapNode; depth: number }) {
  const [expanded, setExpanded] = useState(depth < 2);

  return (
    <div style={{ paddingLeft: depth > 0 ? "1rem" : 0 }}>
      <div
        style={{ cursor: "pointer", display: "inline-flex", alignItems: "center", gap: "0.25rem" }}
        onClick={() => setExpanded(!expanded)}
      >
        {node.children.length > 0 && <span style={{ fontSize: "0.75rem" }}>{expanded ? "▼" : "▶"}</span>}
        <span style={{ fontWeight: depth === 0 ? "bold" : "normal" }}>{node.name}</span>
        {node.content.length > 0 && (
          <span className="badge" style={{ fontSize: "0.7rem" }}>{node.content.length}</span>
        )}
      </div>
      {expanded && node.children.length > 0 && (
        <div style={{ borderLeft: "1px solid var(--border)", marginLeft: "0.5rem" }}>
          {node.children.map((child, i) => (
            <MindMapNodeView key={i} node={child} depth={depth + 1} />
          ))}
        </div>
      )}
    </div>
  );
}
