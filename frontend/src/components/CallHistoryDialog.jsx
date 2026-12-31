import { useEffect, useState } from "react";
import { Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Video, X } from "lucide-react";
import api from "../api";
import Avatar from "./Avatar";

function formatDur(sec) {
  if (!sec) return "0s";
  if (sec < 60) return `${sec}s`;
  return `${Math.floor(sec / 60)}m ${sec % 60}s`;
}

export default function CallHistoryDialog({ currentUser, onClose, onCallBack }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/calls/history")
      .then(({ data }) => setItems(data.items || []))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="ch-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">VOICE &amp; VIDEO</span>
            <h2 id="ch-title"><Phone size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Call History</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close call history"><X size={18} /></button>
        </header>
        <div className="pinned-list">
          {loading ? <p className="quiet-empty">Loading call history…</p> : items.length === 0 ? (
            <p className="quiet-empty">No calls yet.</p>
          ) : items.map((c) => {
            const outgoing = c.caller_id === currentUser.id;
            const other = outgoing ? c.callee : c.caller;
            const icon = c.status === "missed" || c.status === "declined"
              ? <PhoneMissed size={15} style={{ color: "#ef4444" }} />
              : outgoing ? <PhoneOutgoing size={15} /> : <PhoneIncoming size={15} />;
            return (
              <div key={c.id} className="pinned-item" style={{ alignItems: "center" }}>
                {other && <Avatar person={other} className="sender-avatar" />}
                <div className="pinned-item-body">
                  <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    {icon} {other?.full_name || other?.username || "User"}
                    {c.call_type === "video" && <Video size={13} style={{ opacity: 0.7 }} />}
                  </strong>
                  <small>
                    {new Date(c.started_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST · {c.status.toUpperCase()} · {formatDur(c.duration_seconds)}
                  </small>
                </div>
                {onCallBack && (
                  <button
                    type="button"
                    className="icon-button"
                    title={`Call back (${c.call_type})`}
                    aria-label="Call back"
                    onClick={() => { onClose(); onCallBack(c.conversation_id, c.call_type); }}
                  >
                    {c.call_type === "video" ? <Video size={16} /> : <Phone size={16} />}
                  </button>
                )}
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
