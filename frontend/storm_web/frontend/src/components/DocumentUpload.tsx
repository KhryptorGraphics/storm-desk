import { useState, useEffect, useRef } from "react";
import { uploadDocuments, listDocuments } from "../api";

interface Props {
  jobId: string;
}

export default function DocumentUpload({ jobId }: Props) {
  const [files, setFiles] = useState<Array<{ name: string; size: number; mtime: number }>>([]);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const refresh = () => {
    listDocuments(jobId).then((r) => setFiles(r.files)).catch(() => {});
  };

  useEffect(() => {
    refresh();
  }, [jobId]);

  const handleFiles = async (fileList: FileList | File[]) => {
    const arr = Array.from(fileList);
    if (arr.length === 0) return;
    setUploading(true);
    setError(null);
    try {
      await uploadDocuments(jobId, arr);
      refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setUploading(false);
    }
  };

  const formatSize = (bytes: number) => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  };

  return (
    <div className="panel">
      <h3>Document Upload (VectorRM)</h3>
      {error && <div style={{ color: "var(--err)", marginBottom: "0.5rem" }}>{error}</div>}
      <div
        style={{
          border: "2px dashed var(--border)",
          borderRadius: "4px",
          padding: "1.5rem",
          textAlign: "center",
          cursor: "pointer",
          opacity: dragOver ? 0.7 : 1,
        }}
        onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          handleFiles(e.dataTransfer.files);
        }}
        onClick={() => inputRef.current?.click()}
      >
        <p style={{ opacity: 0.7, margin: 0 }}>
          {uploading ? "Uploading..." : "Drag and drop files here or click to browse"}
        </p>
        <input
          ref={inputRef}
          type="file"
          multiple
          style={{ display: "none" }}
          onChange={(e) => e.target.files && handleFiles(e.target.files)}
        />
      </div>
      {files.length > 0 && (
        <div style={{ marginTop: "0.5rem" }}>
          <strong>Uploaded files ({files.length}):</strong>
          <ul style={{ margin: "0.25rem 0 0 1rem", fontSize: "0.85rem" }}>
            {files.map((f, i) => (
              <li key={i}>{f.name} ({formatSize(f.size)})</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
