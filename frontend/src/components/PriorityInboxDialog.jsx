import { useCallback, useEffect, useState } from "react";
import { Inbox, X } from "lucide-react";
import api from "../api";

const CATEGORIES = ["", "urgent", "important", "work", "personal", "low", "neutral"];

export default function PriorityInboxDialog({ onClose, onJumpToConversation }) {
  const [items, setItems] = useState([]);
  const [category, setCategory] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await api.get("/inbox/priority", {
        params: { category: category || undefined, limit: 40 },
      });
      setItems(data.items || []);
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not load priority inbox.");
    } finally {
      setLoading(false);
    }
  }, [category]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="pi-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">INTELLIGENT PRIORITY INBOX</span>
            <h2 id="pi-title"><Inbox size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Priority Inbox</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close priority inbox"><X size={18} /></button>
        </header>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="media-filter-tabs" style={{ flexWrap: "wrap" }}>
          {CATEGORIES.map((c) => (
            <button key={c || "all"} type="button" className={category === c ? "active" : ""} onClick={() => setCategory(c)}>
              {c ? c[0].toUpperCase() + c.slice(1) : "All"}
            </button>
          ))}
        </div>
        <div className="pinned-list">
          {loading ? <p className="quiet-empty">Loading inbox…</p> : items.length === 0 ? (
            <p className="quiet-empty">No messages in this category.</p>
          ) : items.map((item) => (
            <div key={item.message_id} className="pinned-item">
              <button
                type="button"
                className="pinned-item-body"
                onClick={() => { onJumpToConversation?.(item.conversation_id, item.message_id); onClose(); }}
              >
                <strong>[{item.category.toUpperCase()}] {item.reason}</strong>
                <p>{item.content || `[${item.message_type}]`}</p>
                <small>{new Date(item.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</small>
              </button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
