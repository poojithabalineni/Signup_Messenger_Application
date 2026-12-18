import { useMemo, useState } from "react";
import { CalendarClock, X } from "lucide-react";

const TIMEZONES = [
  "Asia/Kolkata",
  "UTC",
  "America/New_York",
  "America/Los_Angeles",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Singapore",
  "Australia/Sydney",
];

function defaultDateAndTime() {
  const target = new Date(Date.now() + 15 * 60 * 1000);
  const year = target.getFullYear();
  const month = String(target.getMonth() + 1).padStart(2, "0");
  const day = String(target.getDate()).padStart(2, "0");
  const hours = String(target.getHours()).padStart(2, "0");
  const mins = String(target.getMinutes()).padStart(2, "0");
  return { date: `${year}-${month}-${day}`, time: `${hours}:${mins}` };
}

export function formatScheduledTime(isoValue, timeZone = "Asia/Kolkata") {
  if (!isoValue) return "";
  try {
    return new Intl.DateTimeFormat("en-IN", {
      timeZone,
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(isoValue));
  } catch {
    return new Date(isoValue).toLocaleString();
  }
}

export default function ScheduleMessageDialog({
  initialContent = "",
  initialItem = null,
  onClose,
  onConfirm,
}) {
  const defaults = useMemo(() => {
    if (initialItem?.scheduled_for) {
      const dt = new Date(initialItem.scheduled_for);
      const year = dt.getFullYear();
      const month = String(dt.getMonth() + 1).padStart(2, "0");
      const day = String(dt.getDate()).padStart(2, "0");
      const hours = String(dt.getHours()).padStart(2, "0");
      const mins = String(dt.getMinutes()).padStart(2, "0");
      return { date: `${year}-${month}-${day}`, time: `${hours}:${mins}` };
    }
    return defaultDateAndTime();
  }, [initialItem]);

  const [content, setContent] = useState(initialItem?.content ?? initialContent);
  const [date, setDate] = useState(defaults.date);
  const [time, setTime] = useState(defaults.time);
  const [timezoneName, setTimezoneName] = useState(
    initialItem?.timezone_name || Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata"
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const previewIso = useMemo(() => {
    if (!date || !time) return "";
    const parsed = new Date(`${date}T${time}:00`);
    return Number.isNaN(parsed.getTime()) ? "" : parsed.toISOString();
  }, [date, time]);

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    if (!content.trim()) {
      setError("Message content cannot be empty.");
      return;
    }
    const parsed = new Date(`${date}T${time}:00`);
    if (Number.isNaN(parsed.getTime()) || parsed.getTime() <= Date.now()) {
      setError("Please select a date and time in the future.");
      return;
    }
    setBusy(true);
    try {
      await onConfirm({
        content: content.trim(),
        scheduled_for: parsed.toISOString(),
        timezone_name: timezoneName,
      });
      onClose();
    } catch (err) {
      setError(err.response?.data?.detail?.message || "Could not schedule message.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={busy ? undefined : onClose}>
      <section
        className="group-modal schedule-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="schedule-msg-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header>
          <div>
            <span className="eyebrow">SCHEDULE DELIVERY</span>
            <h2 id="schedule-msg-title">{initialItem ? "Edit scheduled message" : "Schedule message"}</h2>
          </div>
          <button type="button" className="icon-button" disabled={busy} onClick={onClose} aria-label="Close schedule dialog">
            <X size={18} />
          </button>
        </header>

        <form onSubmit={submit} className="schedule-form">
          <label className="schedule-field">
            <span>Message</span>
            <textarea
              rows={3}
              value={content}
              onChange={(e) => { setContent(e.target.value); setError(""); }}
              placeholder="Write your scheduled message…"
              required
            />
          </label>

          <div className="schedule-datetime-grid">
            <label className="schedule-field">
              <span>Date</span>
              <input type="date" value={date} onChange={(e) => { setDate(e.target.value); setError(""); }} required />
            </label>
            <label className="schedule-field">
              <span>Time</span>
              <input type="time" value={time} onChange={(e) => { setTime(e.target.value); setError(""); }} required />
            </label>
          </div>

          <label className="schedule-field">
            <span>Display timezone</span>
            <select value={timezoneName} onChange={(e) => setTimezoneName(e.target.value)}>
              {!TIMEZONES.includes(timezoneName) && <option value={timezoneName}>{timezoneName}</option>}
              {TIMEZONES.map((tz) => <option key={tz} value={tz}>{tz}</option>)}
            </select>
          </label>

          {previewIso && (
            <div className="schedule-preview-pill">
              <CalendarClock size={15} />
              <span>Scheduled for <strong>{formatScheduledTime(previewIso, timezoneName)}</strong> ({timezoneName})</span>
            </div>
          )}

          {error && <p className="form-error" role="alert">{error}</p>}

          <footer>
            <button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button>
            <button type="submit" className="primary-button" disabled={busy}>
              {busy ? "Saving…" : initialItem ? "Save changes" : "Schedule message"}
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}
