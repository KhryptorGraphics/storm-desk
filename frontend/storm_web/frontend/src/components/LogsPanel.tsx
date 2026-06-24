import { useEffect, useRef, useState, useCallback } from "react";
import { getRun, subscribeEvents, ApiError } from "../api";
import type { JobEvent } from "../types";
import { downloadTextFile } from "../lib/clipboard";

interface Props {
  jobId: string;
}

function fmtTime(ts: string): string {
  try {
    return new Date(ts).toLocaleTimeString();
  } catch {
    return ts;
  }
}

export default function LogsPanel({ jobId }: Props) {
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);

  // Initial load: pull the in-memory events (getRun already returns them).
  useEffect(() => {
    getRun(jobId)
      .then((j) => setEvents(j.events))
      .catch((e: ApiError) => setError(e.message));
  }, [jobId]);

  // Live tail via SSE so new events append without a manual refresh.
  useEffect(() => {
    const unsub = subscribeEvents(jobId, (ev) => {
      setEvents((prev) => {
        // dedupe by ts+stage+message — the SSE replay can re-emit history
        const last = prev[prev.length - 1];
        if (last && last.ts === ev.ts && last.stage === ev.stage && last.message === ev.message) {
          return prev;
        }
        return [...prev, ev];
      });
    });
    return unsub;
  }, [jobId]);

  // Track whether the user is near the bottom; only auto-scroll then.
  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
    stickToBottom.current = nearBottom;
  }, []);

  useEffect(() => {
    if (!stickToBottom.current) return;
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [events]);

  const filtered = events.filter((e) => {
    if (!filter) return true;
    const q = filter.toLowerCase();
    return e.stage.toLowerCase().includes(q) || e.message.toLowerCase().includes(q);
  });

  const copyLogs = async () => {
    const text = filtered
      .map((e) => `[${fmtTime(e.ts)}] [${e.stage}] ${e.message}`)
      .join("\n");
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      setError("Clipboard unavailable in this context");
    }
  };

  const downloadLogs = () => {
    const payload = JSON.stringify(filtered, null, 2);
    downloadTextFile(payload, `events-${jobId}.json`, "application/json");
  };

  return (
    <div className="panel">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.5rem" }}>
        <h3 style={{ margin: 0 }}>Logs ({events.length})</h3>
        <div style={{ display: "flex", gap: "0.5rem" }}>
          <button className="secondary" onClick={copyLogs} disabled={filtered.length === 0}>
            Copy
          </button>
          <button className="secondary" onClick={downloadLogs} disabled={filtered.length === 0}>
            Download
          </button>
        </div>
      </div>
      {error && <div style={{ color: "var(--err)", marginBottom: "0.5rem" }}>{error}</div>}
      <input
        placeholder="Filter by stage or message…"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
        style={{ marginBottom: "0.5rem", width: "100%" }}
      />
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        style={{
          maxHeight: "420px",
          overflowY: "auto",
          fontFamily: "monospace",
          fontSize: "0.8rem",
          background: "var(--bg)",
          border: "1px solid var(--border)",
          borderRadius: "4px",
          padding: "0.5rem",
        }}
      >
        {filtered.length === 0 && (
          <div style={{ color: "var(--muted)" }}>No log events yet.</div>
        )}
        {filtered.map((e, i) => (
          <div key={i} style={{ display: "flex", gap: "0.5rem", padding: "0.1rem 0" }}>
            <span style={{ color: "var(--muted)", flexShrink: 0 }}>{fmtTime(e.ts)}</span>
            <span style={{ color: "var(--accent)", flexShrink: 0 }}>[{e.stage}]</span>
            <span style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{e.message}</span>
          </div>
        ))}
      </div>
    </div>
  );
}