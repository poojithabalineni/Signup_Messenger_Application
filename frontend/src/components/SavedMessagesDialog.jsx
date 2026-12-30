import { useEffect, useState } from "react";
import { Bookmark, Trash2, X } from "lucide-react";
import api from "../api";

function formatIST(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export default function SavedMessagesDialog({ onClose, onJumpToConversation }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/messages/saved/all")
      .then(({ data }) => setItems(data.items || []))
      .catch(() => setError("Could not load saved messages."))
      .finally(() => setLoading(false));
  }, []);

  const unsave = async (messageId) => {
    try {
      await api.delete(`/messages/${messageId}/save`);
      setItems((curr) => curr.filter((m) => m.id !== messageId));
    } catch {
      setError("Could not remove saved message.");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="saved-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">STARRED &amp; BOOKMARKED</span>
            <h2 id="saved-title">Saved messages</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close saved messages">
            <X size={18} />
          </button>
        </header>
        <div className="pinned-list">
          {loading && <p className="quiet-empty">Loading saved messages…</p>}
          {error && <p className="form-error">{error}</p>}
          {!loading && !error && items.length === 0 && (
            <p className="quiet-empty">No saved messages yet. Star any message to bookmark it here.</p>
          )}
          {items.map((msg) => (
            <div key={msg.id} className="pinned-item">
              <button
                type="button"
                className="pinned-item-body"
                onClick={() => { onJumpToConversation?.(msg.conversation_id, msg.id); onClose(); }}
              >
                <strong>{msg.sender?.full_name || "User"}</strong>
                <p>
                  {msg.message_type === "voice"
                    ? "Voice message"
                    : msg.message_type === "attachment"
                      ? msg.attachment?.original_filename || "Attachment"
                      : msg.content}
                </p>
                <small>{formatIST(msg.created_at)} IST</small>
              </button>
              <button type="button" className="icon-button" title="Remove from saved" aria-label="Remove from saved" onClick={() => unsave(msg.id)}>
                <Trash2 size={15} />
              </button>
            </div>
          ))}
        </div>
        <footer>
          <span className="eyebrow" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Bookmark size={13} /> Click to open in chat
          </span>
          <button type="button" className="secondary-button" onClick={onClose}>Close</button>
        </footer>
      </section>
    </div>
  );
}
