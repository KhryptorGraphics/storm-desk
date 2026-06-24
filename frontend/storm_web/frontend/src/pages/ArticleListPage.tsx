import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listArticles, ApiError } from "../api";

interface ArticleSummary {
  id: string;
  topic: string;
  pipeline: string;
  updated_at: string;
}

export default function ArticleListPage() {
  const [items, setItems] = useState<ArticleSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    listArticles()
      .then(setItems)
      .catch((e: ApiError) => setError(e.message));
  }, []);

  return (
    <div>
      <h1>Articles</h1>
      {error && <div className="panel" style={{ color: "var(--err)" }}>{error}</div>}
      <div className="panel">
        <input
          placeholder="Filter articles..."
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          style={{ marginBottom: "0.5rem", width: "100%" }}
        />
        <table>
          <thead>
            <tr>
              <th>Topic</th>
              <th>Pipeline</th>
              <th>Updated</th>
            </tr>
          </thead>
          <tbody>
            {items
              .filter((a) =>
                !filter ||
                a.topic.toLowerCase().includes(filter.toLowerCase()) ||
                a.pipeline.toLowerCase().includes(filter.toLowerCase())
              )
              .map((a) => (
                <tr key={a.id}>
                  <td>
                    <Link to={`/articles/${a.id}`}>{a.topic}</Link>
                  </td>
                  <td>{a.pipeline}</td>
                  <td>{new Date(a.updated_at).toLocaleString()}</td>
                </tr>
              ))}
            {items.filter((a) =>
              !filter ||
              a.topic.toLowerCase().includes(filter.toLowerCase()) ||
              a.pipeline.toLowerCase().includes(filter.toLowerCase())
            ).length === 0 && (
              <tr>
                <td colSpan={3} style={{ color: "var(--muted)" }}>
                  No articles found.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}