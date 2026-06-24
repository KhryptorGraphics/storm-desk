// localStorage-backed secret store for the "Remember in this browser" flow.
//
// Values are stored per-browser, per-origin, unencrypted. The storage key is
// namespaced with a version suffix so a schema change forces a clean break
// rather than a confusing partial read.

const STORAGE_KEY = "storm.secrets.v1";

type SecretMap = Record<string, string>;

function read(): SecretMap {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? (parsed as SecretMap) : {};
  } catch {
    return {};
  }
}

function write(values: SecretMap): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(values));
  } catch {
    // storage may be full or disabled (private mode) — silently drop
  }
}

/** Load every remembered secret. Returns `{}` on miss / parse error. */
export function loadStoredSecrets(): SecretMap {
  return read();
}

/** Overlay `values` onto the existing store (coalescing — last value wins). */
export function saveStoredSecrets(values: SecretMap): void {
  const merged = { ...read(), ...values };
  write(merged);
}

/** Replace the store with exactly `values` (used by the Settings "clear all"). */
export function replaceStoredSecrets(values: SecretMap): void {
  write(values);
}

/** Remove a single key from the store. */
export function clearStoredSecretKey(key: string): void {
  const next = read();
  delete next[key];
  write(next);
}

/** Wipe the entire store. */
export function clearStoredSecrets(): void {
  try {
    localStorage.removeItem(STORAGE_KEY);
  } catch {
    // ignore
  }
}

/** True when at least one remembered value is present. */
export function secretsAreSet(): boolean {
  return Object.keys(read()).length > 0;
}