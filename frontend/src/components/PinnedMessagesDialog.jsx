import { Pin, PinOff, X } from "lucide-react";

function formatIST(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export default function PinnedMessagesDialog({ items = [], onClose, onJump, onUnpin }) {
  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="pinned-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">CONVERSATION HIGHLIGHTS</span>
            <h2 id="pinned-title">Pinned messages ({items.length})</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close pinned messages">
            <X size={18} />
          </button>
        </header>
        <div className="pinned-list">
          {items.length === 0 ? (
            <p className="quiet-empty">No pinned messages in this conversation yet.</p>
          ) : (
            items.map((msg) => (
              <div key={msg.id} className="pinned-item">
                <button type="button" className="pinned-item-body" onClick={() => { onJump?.(msg.id); onClose(); }}>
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
                <button type="button" className="icon-button" title="Unpin message" aria-label="Unpin message" onClick={() => onUnpin?.(msg)}>
                  <PinOff size={15} />
                </button>
              </div>
            ))
          )}
        </div>
        <footer>
          <span className="eyebrow" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <Pin size={13} /> Click a message to jump to it
          </span>
          <button type="button" className="secondary-button" onClick={onClose}>Close</button>
        </footer>
      </section>
    </div>
  );
}
