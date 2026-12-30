import { useState } from "react";
import { Forward, Users, X } from "lucide-react";
import Avatar from "./Avatar";

export default function ForwardMessageDialog({ message, conversations = [], currentUserId, currentConversationId, onClose, onForward }) {
  const [busyId, setBusyId] = useState("");
  const [error, setError] = useState("");

  const targets = conversations.filter((conv) => conv.id !== currentConversationId && !conv.is_blocked_by_me && !conv.has_blocked_me);

  const handleForward = async (targetConvId) => {
    setBusyId(targetConvId);
    setError("");
    try {
      await onForward(message.id, targetConvId);
      onClose();
    } catch (err) {
      setError(err.response?.data?.detail?.message || "Could not forward message.");
    } finally {
      setBusyId("");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={busyId ? undefined : onClose}>
      <section className="group-modal" role="dialog" aria-modal="true" aria-labelledby="forward-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">FORWARD MESSAGE</span>
            <h2 id="forward-title">Choose a conversation</h2>
          </div>
          <button type="button" className="icon-button" disabled={Boolean(busyId)} onClick={onClose} aria-label="Close forward dialog">
            <X size={18} />
          </button>
        </header>
        <div className="pinned-list">
          {targets.length === 0 ? (
            <p className="quiet-empty">No other available conversations to forward to.</p>
          ) : (
            targets.map((conv) => {
              const isGroup = (conv.conversation_type || conv.type) === "group";
              const other = conv.other_participant || conv.participant_details?.find((p) => p.id !== currentUserId);
              const name = isGroup ? conv.group_name || "Unnamed group" : other?.full_name || "Unavailable user";
              return (
                <button
                  type="button"
                  key={conv.id}
                  className="pinned-item forward-target-btn"
                  disabled={Boolean(busyId)}
                  onClick={() => handleForward(conv.id)}
                >
                  {other ? <Avatar person={other} className="small" /> : <div className="avatar small group-avatar"><Users size={15} /></div>}
                  <span style={{ flex: 1, textAlign: "left" }}>
                    <strong>{name}</strong>
                    <small>{isGroup ? "Group chat" : `@${other?.username || "user"}`}</small>
                  </span>
                  <Forward size={15} />
                </button>
              );
            })
          )}
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        <footer>
          <button type="button" className="secondary-button" disabled={Boolean(busyId)} onClick={onClose}>Cancel</button>
        </footer>
      </section>
    </div>
  );
}
