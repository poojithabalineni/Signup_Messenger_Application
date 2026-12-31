import { useCallback, useEffect, useState } from "react";
import { CalendarDays, CheckCircle2, History, Plus, Trash2, X, XCircle } from "lucide-react";
import api from "../api";

export default function TimelineDialog({ conversation, onClose }) {
  const [events, setEvents] = useState([]);
  const [tab, setTab] = useState("active"); // active | past
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [title, setTitle] = useState("");
  const [eventType, setEventType] = useState("milestone");
  const [eventAt, setEventAt] = useState(() => {
    const d = new Date(Date.now() + 5 * 60 * 1000);
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  });
  const [reminderMinutes, setReminderMinutes] = useState("");
  const [pinToChat, setPinToChat] = useState(true);
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await api.get(`/conversations/${conversation.id}/timeline`);
      setEvents(data.items || []);
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not load timeline.");
    } finally {
      setLoading(false);
    }
  }, [conversation.id]);

  useEffect(() => {
    load();
  }, [load]);

  const addEvent = async (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api.post(`/conversations/${conversation.id}/timeline`, {
        event_type: eventType,
        title: title.trim(),
        description: description.trim() || null,
        event_at: new Date(eventAt).toISOString(),
        reminder_minutes_before: reminderMinutes ? Number(reminderMinutes) : null,
        pin_to_chat: pinToChat,
      });
      setTitle("");
      setDescription("");
      setReminderMinutes("");
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not create event.");
    } finally {
      setBusy(false);
    }
  };

  const updateStatus = async (id, status) => {
    try {
      await api.patch(`/timeline/events/${id}`, { status });
      await load();
    } catch {
      setError("Could not update event status.");
    }
  };

  const remove = async (id) => {
    try {
      await api.delete(`/timeline/events/${id}`);
      setEvents((curr) => curr.filter((ev) => ev.id !== id));
    } catch {
      setError("Could not delete event.");
    }
  };

  const nowMs = Date.now();
  const isExpiredOrPast = (ev) =>
    ["due", "completed", "cancelled", "dismissed"].includes(ev.status)
    || new Date(ev.event_at).getTime() <= nowMs;

  const activeEvents = events.filter((ev) => !isExpiredOrPast(ev));
  const pastEvents = events.filter(isExpiredOrPast);
  const shownEvents = tab === "active" ? activeEvents : pastEvents;

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="tl-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">CONVERSATION TIMELINE</span>
            <h2 id="tl-title"><CalendarDays size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Timeline &amp; Events</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close timeline"><X size={18} /></button>
        </header>
        {error && <p className="form-error" role="alert">{error}</p>}
        <form onSubmit={addEvent} className="edit-profile-form" style={{ borderTop: "none", paddingTop: 0 }}>
          <div style={{ display: "flex", gap: 8 }}>
            <select value={eventType} onChange={(e) => setEventType(e.target.value)}>
              <option value="milestone">Milestone</option>
              <option value="decision">Decision</option>
              <option value="deadline">Deadline</option>
              <option value="note">Note</option>
            </select>
            <input style={{ flex: 1 }} required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Event title (e.g. Work progress)" />
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <input style={{ flex: 1 }} type="datetime-local" value={eventAt} onChange={(e) => setEventAt(e.target.value)} />
            <input
              style={{ width: 110 }}
              type="number"
              min="1"
              max="10080"
              value={reminderMinutes}
              onChange={(e) => setReminderMinutes(e.target.value)}
              placeholder="Remind (min)"
              title="Optional reminder minutes before event"
            />
          </div>
          <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Description (optional)" />
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
              <input type="checkbox" checked={pinToChat} onChange={(e) => setPinToChat(e.target.checked)} />
              Pin upcoming event in chat
            </label>
            <button type="submit" className="primary-button" disabled={busy}><Plus size={14} /> Add event</button>
          </div>
        </form>

        <nav className="profile-tabs" role="tablist" aria-label="Event status tabs" style={{ marginTop: 8 }}>
          <button type="button" role="tab" aria-selected={tab === "active"} className={tab === "active" ? "active" : ""} onClick={() => setTab("active")}>
            <CalendarDays size={14} /> Upcoming ({activeEvents.length})
          </button>
          <button type="button" role="tab" aria-selected={tab === "past"} className={tab === "past" ? "active" : ""} onClick={() => setTab("past")}>
            <History size={14} /> Past / Expired ({pastEvents.length})
          </button>
        </nav>

        <div className="pinned-list">
          {loading ? <p className="quiet-empty">Loading timeline…</p> : shownEvents.length === 0 ? (
            <p className="quiet-empty">{tab === "active" ? "No upcoming events." : "No past or expired events yet."}</p>
          ) : shownEvents.map((ev) => (
            <div key={ev.id} className="pinned-item">
              <div className="pinned-item-body">
                <strong>[{ev.event_type}] {ev.title} <small style={{ opacity: 0.7 }}>· {isExpiredOrPast(ev) && ev.status === "confirmed" ? "EXPIRED" : ev.status.toUpperCase()}</small></strong>
                {ev.description && <p>{ev.description}</p>}
                <small>
                  {new Date(ev.event_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST
                  {ev.reminder_minutes_before ? ` · Reminder ${ev.reminder_minutes_before}m before` : ""}
                  {ev.triggered_at ? " · Archived" : ""}
                </small>
              </div>
              <div style={{ display: "flex", gap: 4 }}>
                {ev.status !== "completed" && ev.status !== "cancelled" && (
                  <>
                    <button type="button" className="icon-button" onClick={() => updateStatus(ev.id, "completed")} title="Mark completed" aria-label="Mark completed">
                      <CheckCircle2 size={15} />
                    </button>
                    <button type="button" className="icon-button" onClick={() => updateStatus(ev.id, "cancelled")} title="Cancel event" aria-label="Cancel event">
                      <XCircle size={15} />
                    </button>
                  </>
                )}
                <button type="button" className="icon-button" onClick={() => remove(ev.id)} aria-label="Delete event"><Trash2 size={15} /></button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
