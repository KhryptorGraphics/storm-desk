import { useState, useEffect } from "react";
import { stepCoStorm, getConversation, getMindMap, getReport, ApiError } from "../api";
import { downloadTextFile } from "../lib/clipboard";
import type { ConversationTurn, MindMapNode, Information } from "../types";

interface Props {
  jobId: string;
}

const ROLE_COLORS: Record<string, string> = {
  Guest: "var(--accent)",
  Expert: "var(--ok)",
  Moderator: "var(--warn)",
};

export default function CostormChat({ jobId }: Props) {
  const [turns, setTurns] = useState<ConversationTurn[]>([]);
  const [utterance, setUtterance] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [simulateIntent, setSimulateIntent] = useState<string>("");
  const [expandedTurns, setExpandedTurns] = useState<Set<number>>(new Set());

  // Hydrate conversation from the backend on mount
  useEffect(() => {
    getConversation(jobId)
      .then((t) => setTurns(t))
      .catch(() => {});
  }, [jobId]);

  const toggleTurn = (idx: number) => {
    setExpandedTurns((prev) => {
      const next = new Set(prev);
      if (next.has(idx)) next.delete(idx);
      else next.add(idx);
      return next;
    });
  };

  const handleSend = async () => {
    if (!utterance.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const turn = await stepCoStorm(jobId, { user_utterance: utterance });
      setTurns((prev) => [...prev, turn]);
      setUtterance("");
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const handleStep = async () => {
    setBusy(true);
    setError(null);
    try {
      const turn = await stepCoStorm(jobId, {
        simulate_user: !!simulateIntent,
        simulate_user_intent: simulateIntent || undefined,
      });
      setTurns((prev) => [...prev, turn]);
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  const handleReport = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await getReport(jobId);
      // Download the report as a Markdown file instead of opening an unrevoked
      // object URL in a new tab (the old path leaked one URL per click).
      downloadTextFile(r.report, `costorm-report-${jobId}.md`, "text/markdown");
    } catch (e) {
      setError((e as ApiError).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="panel">
      <h3>Co-STORM Discourse</h3>
      {error && <div style={{ color: "var(--err)", marginBottom: "0.5rem" }}>{error}</div>}

      <div style={{ maxHeight: "500px", overflowY: "auto", marginBottom: "1rem" }}>
        {turns.length === 0 && <p style={{ opacity: 0.6 }}>No conversation yet. Send a message or step the discourse.</p>}
        {turns.map((turn, i) => (
          <TurnCard key={i} turn={turn} idx={i} expanded={expandedTurns.has(i)} onToggle={() => toggleTurn(i)} />
        ))}
      </div>

      <div style={{ display: "flex", gap: "0.5rem", marginBottom: "0.5rem" }}>
        <input
          value={utterance}
          onChange={(e) => setUtterance(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && !busy && handleSend()}
          placeholder="Type a message…"
          style={{ flex: 1 }}
        />
        <button onClick={handleSend} disabled={busy || !utterance.trim()}>
          Send
        </button>
      </div>

      <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
        <select value={simulateIntent} onChange={(e) => setSimulateIntent(e.target.value)} style={{ width: "180px" }}>
          <option value="">No intent</option>
          <option value="curious">Curious</option>
          <option value="skeptical">Skeptical</option>
          <option value="build_on_previous">Build on previous</option>
        </select>
        <button onClick={handleStep} disabled={busy}>
          Next turn
        </button>
        <button onClick={handleReport} disabled={busy} className="secondary">
          Generate report
        </button>
      </div>
    </div>
  );
}

function TurnCard({ turn, idx, expanded, onToggle }: { turn: ConversationTurn; idx: number; expanded: boolean; onToggle: () => void }) {
  const roleColor = ROLE_COLORS[turn.role] ?? "var(--text)";
  const citations = Array.from(turn.utterance.matchAll(/\[(\d+)\]/g)).map((m) => parseInt(m[1]));

  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: "4px", marginBottom: "0.5rem", padding: "0.75rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.25rem" }}>
        <span style={{ fontWeight: "bold", color: roleColor }}>{turn.role || "Unknown"}</span>
        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
          {turn.utterance_type && <span className="badge" style={{ fontSize: "0.75rem" }}>{turn.utterance_type}</span>}
          <button onClick={onToggle} className="secondary" style={{ fontSize: "0.75rem", padding: "2px 8px" }}>
            {expanded ? "−" : "+"}
          </button>
        </div>
      </div>

      <div style={{ marginBottom: "0.25rem" }}>
        {renderUtteranceWithCitations(turn.utterance, citations)}
      </div>

      {turn.claim_to_make && (
        <div style={{ fontSize: "0.85rem", opacity: 0.7, marginBottom: "0.25rem" }}>
          <strong>Claim:</strong> {turn.claim_to_make}
        </div>
      )}

      {expanded && (
        <>
          {turn.queries.length > 0 && (
            <div style={{ fontSize: "0.85rem", marginTop: "0.5rem" }}>
              <strong>Queries:</strong>
              <ul style={{ margin: "0.25rem 0 0 1rem" }}>
                {turn.queries.map((q, qi) => <li key={qi}>{q}</li>)}
              </ul>
            </div>
          )}
          {turn.raw_retrieved_info.length > 0 && (
            <div style={{ fontSize: "0.85rem", marginTop: "0.5rem" }}>
              <strong>Sources ({turn.raw_retrieved_info.length}):</strong>
              {turn.raw_retrieved_info.map((info, ri) => (
                <SourceItem key={ri} info={info} idx={ri + 1} />
              ))}
            </div>
          )}
          {turn.role_description && (
            <div style={{ fontSize: "0.8rem", opacity: 0.6, marginTop: "0.5rem" }}>
              <strong>Role:</strong> {turn.role_description}
            </div>
          )}
        </>
      )}
    </div>
  );
}

function renderUtteranceWithCitations(text: string, citations: number[]) {
  if (citations.length === 0) return <span>{text}</span>;
  const parts = text.split(/(\[\d+\])/g);
  return parts.map((part, i) => {
    const match = part.match(/^\[(\d+)\]$/);
    if (match) {
      return (
        <span key={i} className="badge" style={{ cursor: "pointer", fontSize: "0.75rem", margin: "0 2px" }}>
          [{match[1]}]
        </span>
      );
    }
    return <span key={i}>{part}</span>;
  });
}

function SourceItem({ info, idx }: { info: Information; idx: number }) {
  const [showFull, setShowFull] = useState(false);
  return (
    <div style={{ border: "1px solid var(--border)", borderRadius: "4px", padding: "0.5rem", marginTop: "0.25rem" }}>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <span style={{ fontWeight: "bold", fontSize: "0.85rem" }}>
          [{idx}] {info.title || info.url}
        </span>
        <a href={info.url} target="_blank" rel="noopener" style={{ fontSize: "0.75rem" }}>↗</a>
      </div>
      <div style={{ fontSize: "0.8rem", opacity: 0.7, marginTop: "0.25rem" }}>
        {showFull
          ? info.snippets.join(" ")
          : info.snippets.join(" ").slice(0, 200) + (info.snippets.join(" ").length > 200 ? "…" : "")}
      </div>
      {info.snippets.join(" ").length > 200 && (
        <button onClick={() => setShowFull(!showFull)} className="secondary" style={{ fontSize: "0.7rem", marginTop: "0.25rem" }}>
          {showFull ? "Less" : "More"}
        </button>
      )}
    </div>
  );
}
