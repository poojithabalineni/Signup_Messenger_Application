import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Phone, PhoneIncoming, PhoneMissed, PhoneOutgoing, Search, Video } from "lucide-react";
import api from "../api";
import Avatar from "./Avatar";

const FILTERS = ["All", "Missed", "Incoming", "Outgoing", "Voice", "Video"];

function formatDur(sec) {
  if (!sec) return "0s";
  if (sec < 60) return `${sec}s`;
  return `${Math.floor(sec / 60)}m ${sec % 60}s`;
}

/**
 * Full-page Calls section replacing the floating CallHistory modal.
 */
export default function CallsPage({ currentUser, onBack, onCallBack }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("All");

  useEffect(() => {
    api.get("/calls/history?limit=100")
      .then(({ data }) => setItems(data.items || []))
      .finally(() => setLoading(false));
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return items.filter((c) => {
      const outgoing = c.caller_id === currentUser.id;
      const other = outgoing ? c.callee : c.caller;
      if (filter === "Missed" && c.status !== "missed") return false;
      if (filter === "Incoming" && outgoing) return false;
      if (filter === "Outgoing" && !outgoing) return false;
      if (filter === "Voice" && c.call_type !== "voice") return false;
      if (filter === "Video" && c.call_type !== "video") return false;
      if (q) {
        const name = `${other?.full_name || ""} ${other?.username || ""}`.toLowerCase();
        if (!name.includes(q)) return false;
      }
      return true;
    });
  }, [items, filter, search, currentUser.id]);

  return (
    <section className="wa-full-page" aria-label="Calls">
      <header className="chat-header">
        <button type="button" className="icon-button" onClick={onBack} title="Back to chats" aria-label="Back to chats">
          <ArrowLeft size={19} />
        </button>
        <div className="chat-contact">
          <strong>Calls</strong>
          <span className="presence-text">{items.length} recent call{items.length === 1 ? "" : "s"}</span>
        </div>
      </header>

      <div style={{ padding: "16px clamp(16px, 4vw, 48px)", display: "flex", flexDirection: "column", gap: 14, flex: 1, minHeight: 0, overflowY: "auto" }}>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
          <label className="search-field" style={{ flex: 1, minWidth: 220, margin: 0 }}>
            <Search size={16} />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search call history…" />
          </label>
        </div>

        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {FILTERS.map((f) => (
            <button key={f} type="button" className={`filter-tab ${filter === f ? "active" : ""}`} onClick={() => setFilter(f)}>
              {f}
            </button>
          ))}
        </div>

        {loading ? (
          <p className="quiet-empty">Loading call history…</p>
        ) : filtered.length === 0 ? (
          <div className="welcome-panel" style={{ marginTop: 40 }}>
            <div className="welcome-empty-icon"><Phone size={28} /></div>
            <h2>No calls found</h2>
            <p>Start a voice or video call from any conversation.</p>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {filtered.map((c) => {
              const outgoing = c.caller_id === currentUser.id;
              const other = outgoing ? c.callee : c.caller;
              const isMissed = c.status === "missed" || c.status === "declined";
              const Icon = isMissed ? PhoneMissed : outgoing ? PhoneOutgoing : PhoneIncoming;
              return (
                <div
                  key={c.id}
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 12,
                    padding: "12px 14px",
                    borderRadius: 12,
                    background: "var(--wa-surface)",
                    border: "1px solid var(--wa-border)",
                  }}
                >
                  {other && <Avatar person={other} />}
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <strong style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 15, color: isMissed ? "#f87171" : "var(--wa-text)" }}>
                      <Icon size={15} />
                      {other?.full_name || other?.username || "User"}
                    </strong>
                    <small style={{ color: "var(--wa-text-secondary)", fontSize: 12 }}>
                      {outgoing ? "Outgoing" : "Incoming"} · {c.call_type === "video" ? "Video" : "Voice"} · {c.status.toUpperCase()} · {formatDur(c.duration_seconds)} · {new Date(c.started_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST
                    </small>
                  </div>
                  <button
                    type="button"
                    className="icon-button"
                    title={`Start ${c.call_type} call`}
                    aria-label={`Call ${other?.full_name || "user"}`}
                    onClick={() => onCallBack?.(c.conversation_id, c.call_type)}
                  >
                    {c.call_type === "video" ? <Video size={18} /> : <Phone size={18} />}
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
