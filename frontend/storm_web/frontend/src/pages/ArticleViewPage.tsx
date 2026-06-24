import { useEffect, useState } from "react";
import { useParams, Link } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import { getArticleById, ApiError } from "../api";
import { copyToClipboard, downloadTextFile, markdownToPlainText } from "../lib/clipboard";
import { useToast } from "../components/Toast";
import type { Article } from "../types";

export default function ArticleViewPage() {
  const { toast } = useToast();
  const { id } = useParams<{ id: string }>();
  const [article, setArticle] = useState<Article | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    getArticleById(id)
      .then(setArticle)
      .catch((e: ApiError) => setError(e.message));
  }, [id]);

  if (error) return <div className="panel" style={{ color: "var(--err)" }}>{error}</div>;
  if (!article) return <p>Loading…</p>;

  const handleCopyMarkdown = async () => {
    const ok = await copyToClipboard(article.body);
    toast(ok ? "Article copied (Markdown)" : "Copy failed", ok ? "success" : "error");
  };
  const handleDownload = () => {
    const slug = article.topic.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "article";
    downloadTextFile(article.body, `${slug}.md`, "text/markdown");
  };
  const handleCopyText = async () => {
    const ok = await copyToClipboard(markdownToPlainText(article.body));
    toast(ok ? "Article copied (plain text)" : "Copy failed", ok ? "success" : "error");
  };


  return (
    <div>
      <Link to="/articles">
        <button className="secondary">Back</button>
      </Link>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "0.75rem" }}>
        <h1 style={{ margin: 0 }}>{article.topic}</h1>
        <div style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
          <button className="secondary" onClick={handleCopyMarkdown}>Copy Markdown</button>
          <button className="secondary" onClick={handleDownload}>Download .md</button>
          <button className="secondary" onClick={handleCopyText}>Copy as text</button>
        </div>
      </div>
      <div className="panel article-prose">
        <ReactMarkdown>{article.body}</ReactMarkdown>
      </div>
      {article.references.length > 0 && (
        <div className="panel">
          <h3>References</h3>
          <ol>
            {article.references.map((r) => (
              <li key={r.index}>
                <a href={r.url} target="_blank" rel="noreferrer">{r.title || r.url}</a>
                {r.description && <span style={{ color: "var(--muted)" }}> — {r.description}</span>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}