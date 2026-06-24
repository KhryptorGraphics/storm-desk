// Shared clipboard helper with a graceful fallback for browsers/contexts
// where `navigator.clipboard` is unavailable (insecure origin, older engines).
//
// Returns true on success; callers surface a toast on false.

export async function copyToClipboard(text: string): Promise<boolean> {
  // Preferred path: the async Clipboard API.
  if (navigator.clipboard && window.isSecureContext) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // fall through to the legacy path
    }
  }
  // Legacy fallback: a hidden textarea + execCommand("copy").
  try {
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

/** Trigger a browser download of `text` as a file, then revoke the object URL. */
export function downloadTextFile(text: string, filename: string, mime = "text/plain"): void {
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  // revoke after a short delay so the click has a chance to dispatch
  setTimeout(() => URL.revokeObjectURL(url), 5000);
}

/** Strip common markdown syntax for a plain-text copy (e.g. paste into Slack). */
export function markdownToPlainText(md: string): string {
  return md
    .replace(/^#{1,6}\s+/gm, "") // headers
    .replace(/\*\*(.+?)\*\*/g, "$1") // bold
    .replace(/\*(.+?)\*/g, "$1") // italic
    .replace(/`{1,3}[^`]*`{1,3}/g, (m) => m.replace(/`/g, "")) // inline code / code fences
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1") // links -> text
    .replace(/^>\s?/gm, ""); // blockquotes
}