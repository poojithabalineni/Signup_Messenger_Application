import { useState } from "react";
import { Timer, X } from "lucide-react";
import api from "../api";

const PRESETS = [
  { label: "Off", value: 0 },
  { label: "1 minute", value: 60 },
  { label: "5 minutes", value: 300 },
  { label: "1 hour", value: 3600 },
  { label: "24 hours", value: 86400 },
  { label: "7 days", value: 604800 },
  { label: "30 days", value: 2592000 },
];

export function formatDisappearingLabel(seconds) {
  if (!seconds || seconds <= 0) return "Off";
  if (seconds % 86400 === 0) {
    const d = seconds / 86400;
    return `${d} day${d === 1 ? "" : "s"}`;
  }
  if (seconds % 3600 === 0) {
    const h = seconds / 3600;
    return `${h} hour${h === 1 ? "" : "s"}`;
  }
  const m = Math.max(1, Math.round(seconds / 60));
  return `${m} minute${m === 1 ? "" : "s"}`;
}

export default function DisappearingMessagesDialog({ conversation, onClose, onUpdated }) {
  const currentDuration = conversation?.disappearing_duration_seconds || 0;
  const isPreset = PRESETS.some((p) => p.value === currentDuration);
  const [selectedPreset, setSelectedPreset] = useState(isPreset ? String(currentDuration) : "custom");
  const [customValue, setCustomValue] = useState(() => {
    if (isPreset || !currentDuration) return "10";
    if (currentDuration % 86400 === 0) return String(currentDuration / 86400);
    if (currentDuration % 3600 === 0) return String(currentDuration / 3600);
    return String(Math.max(1, Math.round(currentDuration / 60)));
  });
  const [customUnit, setCustomUnit] = useState(() => {
    if (isPreset || !currentDuration) return "minutes";
    if (currentDuration % 86400 === 0) return "days";
    if (currentDuration % 3600 === 0) return "hours";
    return "minutes";
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const isGroup = (conversation?.conversation_type || conversation?.type) === "group";

  const save = async (event) => {
    event.preventDefault();
    setError("");
    let payload;
    if (selectedPreset === "custom") {
      const val = Number(customValue);
      if (!Number.isInteger(val) || val < 1) {
        setError("Enter a valid positive whole number.");
        return;
      }
      const multipliers = { minutes: 60, hours: 3600, days: 86400 };
      const total = val * multipliers[customUnit];
      if (total < 60 || total > 31536000) {
        setError("Custom duration must be between 1 minute and 365 days.");
        return;
      }
      payload = { custom_value: val, custom_unit: customUnit };
    } else {
      payload = { duration_seconds: Number(selectedPreset) };
    }

    setBusy(true);
    try {
      const { data } = await api.put(`/conversations/${conversation.id}/disappearing-messages`, payload);
      onUpdated?.(data);
      onClose();
    } catch (err) {
      setError(err.response?.data?.detail?.message || "Could not update disappearing messages.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={busy ? undefined : onClose}>
      <section
        className="group-modal disappearing-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="disappearing-title"
        onClick={(e) => e.stopPropagation()}
      >
        <header>
          <div>
            <span className="eyebrow">CONVERSATION PRIVACY</span>
            <h2 id="disappearing-title">Disappearing messages</h2>
          </div>
          <button type="button" className="icon-button" disabled={busy} onClick={onClose} aria-label="Close disappearing messages settings">
            <X size={18} />
          </button>
        </header>

        <form onSubmit={save} className="disappearing-form">
          <p className="disappearing-note">
            <Timer size={15} />
            <span>
              Off by default. When enabled, <strong>new messages</strong> sent in this chat will automatically expire for{" "}
              {isGroup ? "all participants in this group" : "both participants in this conversation"}.
              Existing older messages are not deleted.
            </span>
          </p>

          <div className="disappearing-options" role="radiogroup" aria-label="Disappearing message duration">
            {PRESETS.map((preset) => (
              <label key={preset.value} className={`disappearing-option ${selectedPreset === String(preset.value) ? "active" : ""}`}>
                <input
                  type="radio"
                  name="disappearingPreset"
                  value={String(preset.value)}
                  checked={selectedPreset === String(preset.value)}
                  onChange={(e) => { setSelectedPreset(e.target.value); setError(""); }}
                />
                <span>{preset.label}</span>
              </label>
            ))}
            <label className={`disappearing-option ${selectedPreset === "custom" ? "active" : ""}`}>
              <input
                type="radio"
                name="disappearingPreset"
                value="custom"
                checked={selectedPreset === "custom"}
                onChange={(e) => { setSelectedPreset(e.target.value); setError(""); }}
              />
              <span>Custom duration</span>
            </label>
          </div>

          {selectedPreset === "custom" && (
            <div className="disappearing-custom-row">
              <input
                type="number"
                min={1}
                max={36500}
                value={customValue}
                onChange={(e) => { setCustomValue(e.target.value); setError(""); }}
                aria-label="Custom duration value"
              />
              <select
                value={customUnit}
                onChange={(e) => { setCustomUnit(e.target.value); setError(""); }}
                aria-label="Custom duration unit"
              >
                <option value="minutes">Minutes</option>
                <option value="hours">Hours</option>
                <option value="days">Days</option>
              </select>
            </div>
          )}

          {error && <p className="form-error" role="alert">{error}</p>}

          <footer>
            <button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button>
            <button type="submit" className="primary-button" disabled={busy}>
              {busy ? "Saving…" : "Save setting"}
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}
