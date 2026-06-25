import { useEffect, useState, useCallback } from "react";
import { getLlmProviders, getRetrievers, getStoredSecrets, putSecrets, deleteSecret } from "../api";
import { clearStoredSecrets, clearStoredSecretKey, secretsAreSet } from "../lib/secretStore";
import type { LlmProvider, RetrieverProvider } from "../types";
import type { SecretStatus } from "../api";
import { useToast } from "../components/Toast";

// The full set of env-var keys the backend tracks. Mirrors
// backend.config.ALL_SECRET_KEYS so the Settings page can list every key
// without a separate endpoint. Kept in sync manually; the redacted endpoint
// confirms set/missing for each.
const ALL_SECRET_KEYS = [
  "OPENAI_API_KEY",
  "ANTHROPIC_API_KEY",
  "GEMINI_API_KEY",
  "DEEPSEEK_API_KEY",
  "GROQ_API_KEY",
  "MISTRAL_API_KEY",
  "OLLAMA_API_BASE",
  "AZURE_API_KEY",
  "AZURE_API_BASE",
  "AZURE_API_VERSION",
  "NVIDIA_API_KEY",
  "YDC_API_KEY",
  "BING_SEARCH_API_KEY",
  "SERPER_API_KEY",
  "BRAVE_API_KEY",
  "SEARXNG_API_URL",
  "SEARXNG_API_KEY",
  "TAVILY_API_KEY",
  "GOOGLE_SEARCH_API_KEY",
  "GOOGLE_CSE_ID",
  "AZURE_AI_SEARCH_API_KEY",
  "AZURE_AI_SEARCH_URL",
  "AZURE_AI_SEARCH_INDEX_NAME",
  "QDRANT_API_KEY",
  "QDRANT_URL",
  "ENCODER_API_TYPE",
] as const;

export default function SettingsPage() {
  const { toast } = useToast();
  const [status, setStatus] = useState<Record<string, SecretStatus>>({});
  const [providers, setProviders] = useState<LlmProvider[]>([]);
  const [retrievers, setRetrievers] = useState<RetrieverProvider[]>([]);
  // per-key input values typed by the user (only for keys being set)
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [browserHasSecrets, setBrowserHasSecrets] = useState(false);

  const refresh = useCallback(() => {
    getStoredSecrets().then(setStatus).catch(() => toast("Failed to load secret status", "error"));
    setBrowserHasSecrets(secretsAreSet());
  }, [toast]);

  useEffect(() => {
    refresh();
    getLlmProviders().then(setProviders).catch(() => {});
    getRetrievers().then(setRetrievers).catch(() => {});
  }, [refresh]);

  // Build a friendly label for each key from the provider/retriever registries.
  const labelFor = (key: string): string => {
    const llm = providers.find((p) => p.key_env === key);
    if (llm) return `${llm.key} (LLM)`;
    for (const r of retrievers) {
      if (r.keys.includes(key)) return `${r.key} (retriever)`;
    }
    return key;
  };

  const handleSave = async (key: string) => {
    const value = (inputs[key] ?? "").trim();
    if (!value) {
      toast("Enter a value first", "error");
      return;
    }
    setBusy((b) => ({ ...b, [key]: true }));
    try {
      await putSecrets({ [key]: value });
      toast(`Saved ${key} to secrets.toml`, "success");
      setInputs((i) => ({ ...i, [key]: "" }));
      refresh();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy((b) => ({ ...b, [key]: false }));
    }
  };

  const handleClearServer = async (key: string) => {
    if (!window.confirm(`Remove ${key} from secrets.toml on the server?`)) return;
    setBusy((b) => ({ ...b, [key]: true }));
    try {
      await deleteSecret(key);
      toast(`Removed ${key} from secrets.toml`, "success");
      refresh();
    } catch (e) {
      toast((e as Error).message, "error");
    } finally {
      setBusy((b) => ({ ...b, [key]: false }));
    }
  };

  const handleClearBrowser = (key: string) => {
    clearStoredSecretKey(key);
    setBrowserHasSecrets(secretsAreSet());
    toast(`Cleared ${key} from this browser`, "info");
  };

  const handleClearAllBrowser = () => {
    if (!window.confirm("Remove all remembered API keys from this browser?")) return;
    clearStoredSecrets();
    setBrowserHasSecrets(false);
    toast("Cleared all browser-stored keys", "info");
  };

  return (
    <div>
      <h1>Settings</h1>
      <div className="panel">
        <p style={{ color: "var(--muted)", marginTop: 0 }}>
          Manage API keys persisted to the server-side <code>secrets.toml</code> and keys remembered
          in this browser. Values are never echoed back by the server.
        </p>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: "1rem" }}>
          <span style={{ color: "var(--muted)", fontSize: "0.85rem" }}>
            Browser-stored keys: {browserHasSecrets ? "present" : "none"}
          </span>
          <button className="secondary" onClick={handleClearAllBrowser} disabled={!browserHasSecrets}>
            Clear all browser keys
          </button>
        </div>
      </div>

      <div className="panel">
        <h3>API keys</h3>
        <table>
          <thead>
            <tr>
              <th>Key</th>
              <th>Server</th>
              <th>Set value</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {ALL_SECRET_KEYS.map((key) => {
              const st = status[key] ?? "missing";
              return (
                <tr key={key}>
                  <td>
                    <div>{key}</div>
                    <div style={{ color: "var(--muted)", fontSize: "0.75rem" }}>{labelFor(key)}</div>
                  </td>
                  <td>
                    <span className={`badge ${st === "set" ? "completed" : "queued"}`}>{st}</span>
                  </td>
                  <td>
                    <input
                      type="password"
                      placeholder={st === "set" ? "•••••• (set — enter new to replace)" : "Enter value"}
                      value={inputs[key] ?? ""}
                      onChange={(e) => setInputs((i) => ({ ...i, [key]: e.target.value }))}
                      style={{ width: "100%" }}
                    />
                  </td>
                  <td>
                    <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                      <button
                        className="secondary"
                        disabled={busy[key] || !(inputs[key] ?? "").trim()}
                        onClick={() => handleSave(key)}
                      >
                        Save to secrets.toml
                      </button>
                      {st === "set" && (
                        <button
                          className="secondary"
                          disabled={busy[key]}
                          onClick={() => handleClearServer(key)}
                        >
                          Clear server
                        </button>
                      )}
                      <button
                        className="secondary"
                        onClick={() => handleClearBrowser(key)}
                      >
                        Clear browser
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}