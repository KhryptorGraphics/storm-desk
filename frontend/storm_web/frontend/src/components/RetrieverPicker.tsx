import { useEffect, useState } from "react";
import { getRetrievers } from "../api";
import { loadStoredSecrets } from "../lib/secretStore";
import type { RetrieverProvider } from "../types";

interface Props {
  value: string;
  onChange: (r: string) => void;
  secrets: Record<string, string>;
  setSecrets: (s: Record<string, string>) => void;
}

export default function RetrieverPicker({ value, onChange, secrets, setSecrets }: Props) {
  const [retrievers, setRetrievers] = useState<RetrieverProvider[]>([]);

  useEffect(() => {
    getRetrievers().then(setRetrievers).catch(() => {});
  }, []);

  // Hydrate each retriever secret from localStorage on first load. The typed
  // value (controlled prop) still wins once the user edits.
  useEffect(() => {
    if (!retrievers.length) return;
    const current = retrievers.find((r) => r.key === value);
    if (!current || current.keys.length === 0) return;
    const stored = loadStoredSecrets();
    const next: Record<string, string> = {};
    let changed = false;
    for (const k of current.keys) {
      if (!secrets[k] && stored[k]) {
        next[k] = stored[k];
        changed = true;
      }
    }
    if (changed) setSecrets({ ...secrets, ...next });
    // run once per retriever selection; secrets intentionally excluded
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, retrievers]);

  const current = retrievers.find((r) => r.key === value);

  return (
    <div>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {retrievers.map((r) => (
          <option key={r.key} value={r.key}>
            {r.key} ({r.class})
          </option>
        ))}
      </select>
      {current && current.keys.length > 0 && (
        <div style={{ marginTop: "0.5rem" }}>
          {current.keys.map((k) => (
            <div key={k} className="form-row" style={{ marginBottom: "0.5rem" }}>
              <label>{k}</label>
              <input
                type="password"
                placeholder={`Value (leave empty to use secrets.toml)`}
                value={secrets[k] ?? ""}
                onChange={(e) => setSecrets({ ...secrets, [k]: e.target.value })}
              />
            </div>
          ))}
        </div>
      )}
      {value === "vector" && (
        <p style={{ color: "var(--warn)", fontSize: "0.85rem", marginTop: "0.5rem" }}>
          VectorRM requires uploaded documents. Use the upload dropzone on the run detail page after submission.
        </p>
      )}
    </div>
  );
}