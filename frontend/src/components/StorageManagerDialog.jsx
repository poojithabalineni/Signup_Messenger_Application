import { useEffect, useState } from "react";
import { HardDrive, X } from "lucide-react";
import api from "../api";

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export default function StorageManagerDialog({ onClose }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/storage/summary")
      .then((res) => setData(res.data))
      .catch(() => setError("Could not load storage usage."))
      .finally(() => setLoading(false));
  }, []);

  const total = data?.total_bytes || 0;
  const cats = data?.categories || { images: 0, videos: 0, documents: 0, audio: 0 };
  const rows = [
    { label: "Images", value: cats.images, color: "#00a884" },
    { label: "Videos", value: cats.videos, color: "#3b82f6" },
    { label: "Documents", value: cats.documents, color: "#f59e0b" },
    { label: "Audio / Voice", value: cats.audio, color: "#a855f7" },
  ];

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="storage-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">STORAGE MANAGER</span>
            <h2 id="storage-title"><HardDrive size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Storage Usage</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close storage manager"><X size={18} /></button>
        </header>
        {error && <p className="form-error" role="alert">{error}</p>}
        {loading ? <p className="quiet-empty">Calculating real storage usage…</p> : (
          <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div style={{ padding: 14, borderRadius: 12, background: "rgba(0,168,132,0.12)", border: "1px solid rgba(0,168,132,0.28)" }}>
              <small style={{ opacity: 0.75 }}>Total Attachment Storage</small>
              <div style={{ fontSize: 24, fontWeight: 700, marginTop: 2 }}>{formatBytes(total)}</div>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              {rows.map((r) => {
                const pct = total > 0 ? Math.min(100, Math.round((r.value / total) * 100)) : 0;
                return (
                  <div key={r.label} style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 13 }}>
                      <span>{r.label}</span>
                      <strong>{formatBytes(r.value)} ({pct}%)</strong>
                    </div>
                    <div style={{ height: 6, borderRadius: 999, background: "rgba(255,255,255,0.1)", overflow: "hidden" }}>
                      <div style={{ height: "100%", width: `${pct}%`, background: r.color, borderRadius: 999 }} />
                    </div>
                  </div>
                );
              })}
            </div>
            {(data?.conversations || []).length > 0 && (
              <div className="pinned-list">
                <div className="list-label">BY CONVERSATION</div>
                {data.conversations.map((c) => (
                  <div key={c.conversation_id} className="pinned-item">
                    <div className="pinned-item-body">
                      <strong>{c.name}</strong>
                      <small>{c.file_count} file{c.file_count === 1 ? "" : "s"}</small>
                    </div>
                    <strong>{formatBytes(c.total_bytes)}</strong>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
