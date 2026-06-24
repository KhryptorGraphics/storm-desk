import { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { getArticle, ApiError } from "../api";
import { copyToClipboard, downloadTextFile, markdownToPlainText } from "../lib/clipboard";
import { useToast } from "./Toast";
import type { Article, ReferenceEntry } from "../types";

interface Props {
  jobId: string;
}

export default function ArticleView({ jobId }: Props) {
  const { toast } = useToast();
  const [article, setArticle] = useState<Article | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = () => {
    setLoading(true);
    getArticle(jobId)
      .then(setArticle)
      .catch((e: ApiError) => {
        if (e.status === 404) {
          setArticle(null);
          setError(null);
        } else {
          setError(e.message);
        }
      })
      .finally(() => setLoading(false));
  };

  useEffect(load, [jobId]);

  const handleCopyMarkdown = async () => {
    if (!article) return;
    const ok = await copyToClipboard(article.body);
    toast(ok ? "Article copied (Markdown)" : "Copy failed", ok ? "success" : "error");
  };

  const handleDownload = () => {
    if (!article) return;
    const slug = article.topic.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "article";
    downloadTextFile(article.body, `${slug}.md`, "text/markdown");
  };

  const handleCopyText = async () => {
    if (!article) return;
    const ok = await copyToClipboard(markdownToPlainText(article.body));
    toast(ok ? "Article copied (plain text)" : "Copy failed", ok ? "success" : "error");
  };

  if (loading) return <div className="panel"><p>Loading article…</p></div>;
  if (error) return <div className="panel" style={{ color: "var(--err)" }}>{error}</div>;
  if (!article)
    return (
      <div className="panel">
        <h3>Article</h3>
        <p style={{ color: "var(--muted)" }}>Article not ready yet. It appears when the run completes.</p>
      </div>
    );

  return (
    <div className="panel">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
        <h3 style={{ margin: 0 }}>Article: {article.topic}</h3>
        <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
          <button className="secondary" onClick={handleCopyMarkdown}>Copy Markdown</button>
          <button className="secondary" onClick={handleDownload}>Download .md</button>
          <button className="secondary" onClick={handleCopyText}>Copy as text</button>
          <button className="secondary" onClick={load}>Refresh</button>
        </div>
      </div>
      <div className="article-prose">
        <ReactMarkdown>{article.body}</ReactMarkdown>
      </div>
      {article.references.length > 0 && (
        <details style={{ marginTop: "1rem" }}>
          <summary style={{ cursor: "pointer", color: "var(--muted)" }}>
            References ({article.references.length})
          </summary>
          <ol>
            {article.references.map((r: ReferenceEntry) => (
              <li key={r.index} style={{ marginBottom: "0.3rem" }}>
                <a href={r.url} target="_blank" rel="noreferrer">
                  {r.title || r.url}
                </a>
                {r.description && <span style={{ color: "var(--muted)" }}> — {r.description}</span>}
              </li>
            ))}
          </ol>
        </details>
      )}
    </div>
  );
}