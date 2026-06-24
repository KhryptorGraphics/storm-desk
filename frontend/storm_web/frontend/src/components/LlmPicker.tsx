import { useEffect, useState } from "react";
import { getLlmProviders } from "../api";
import { loadStoredSecrets } from "../lib/secretStore";
import type { LlmProvider } from "../types";

interface Props {
  value: string;
  onChange: (p: string) => void;
  secret: string;
  onSecretChange: (s: string) => void;
  roles: string[];
  lmModels: Record<string, string>;
  setLmModels: (m: Record<string, string>) => void;
}

export default function LlmPicker({
  value,
  onChange,
  secret,
  onSecretChange,
  roles,
  lmModels,
  setLmModels,
}: Props) {
  const [providers, setProviders] = useState<LlmProvider[]>([]);
  const [showRoles, setShowRoles] = useState(false);

  useEffect(() => {
    getLlmProviders().then(setProviders).catch(() => {});
  }, []);

  // Hydrate the API-key input from localStorage the first time the provider is
  // known. The typed value (controlled prop) still wins once the user edits.
  useEffect(() => {
    if (!providers.length) return;
    const current = providers.find((p) => p.key === value);
    const keyEnv = current?.key_env;
    if (keyEnv && !secret) {
      const stored = loadStoredSecrets()[keyEnv];
      if (stored) onSecretChange(stored);
    }
    // run once per provider selection; secret intentionally excluded
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, providers]);

  const current = providers.find((p) => p.key === value);

  return (
    <div>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {providers.map((p) => (
          <option key={p.key} value={p.key}>
            {p.key} ({p.default_model})
          </option>
        ))}
      </select>
      {current?.requires_key && (
        <div style={{ marginTop: "0.5rem" }}>
          <input
            type="password"
            placeholder={`API key (leave empty to use secrets.toml)`}
            value={secret}
            onChange={(e) => onSecretChange(e.target.value)}
          />
        </div>
      )}
      <div style={{ marginTop: "0.5rem" }}>
        <button className="secondary" onClick={() => setShowRoles((v) => !v)}>
          {showRoles ? "Hide" : "Show"} per-role model overrides
        </button>
      </div>
      {showRoles && (
        <div style={{ marginTop: "0.75rem" }}>
          {roles.map((role) => (
            <div key={role} className="form-row" style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
              <label style={{ width: "200px", margin: 0 }}>{role}</label>
              <input
                placeholder={current?.default_model ?? ""}
                value={lmModels[role] ?? ""}
                onChange={(e) => setLmModels({ ...lmModels, [role]: e.target.value })}
              />
            </div>
          ))}
        </div>
      )}
    </div>
  );
}