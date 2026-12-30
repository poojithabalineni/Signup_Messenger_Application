import { useState } from "react";
import { Palette, X } from "lucide-react";
import api from "../api";

const WALLPAPERS = [
  { id: "default", label: "Default" },
  { id: "aurora", label: "Aurora" },
  { id: "ocean", label: "Ocean" },
  { id: "sunset", label: "Sunset" },
  { id: "midnight", label: "Midnight" },
  { id: "minimal", label: "Minimal" },
];

const COLORS = [
  { label: "Theme default", value: "" },
  { label: "Soft slate", value: "#0f172a" },
  { label: "Deep teal", value: "#042f2e" },
  { label: "Warm sand", value: "#fef3c7" },
  { label: "Sky mist", value: "#e0f2fe" },
  { label: "Lavender", value: "#f3e8ff" },
];

export default function ChatCustomizationDialog({ conversation, onClose, onSaved }) {
  const prefs = conversation?.preferences || {};
  const [wallpaper, setWallpaper] = useState(prefs.wallpaper || "default");
  const [backgroundColor, setBackgroundColor] = useState(prefs.background_color || "");
  const [bubbleStyle, setBubbleStyle] = useState(prefs.bubble_style || "rounded");
  const [fontSize, setFontSize] = useState(prefs.font_size || "medium");
  const [notificationsEnabled, setNotificationsEnabled] = useState(prefs.notifications_enabled ?? true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data } = await api.put(`/conversations/${conversation.id}/preferences`, {
        wallpaper,
        background_color: backgroundColor || null,
        bubble_style: bubbleStyle,
        font_size: fontSize,
        notifications_enabled: notificationsEnabled,
      });
      onSaved?.(data);
      onClose();
    } catch (err) {
      setError(err.response?.data?.detail?.message || "Could not save chat preferences.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={busy ? undefined : onClose}>
      <section className="group-modal" role="dialog" aria-modal="true" aria-labelledby="custom-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">PERSONAL CHAT APPEARANCE</span>
            <h2 id="custom-title">Customize this chat</h2>
          </div>
          <button type="button" className="icon-button" disabled={busy} onClick={onClose} aria-label="Close chat customization">
            <X size={18} />
          </button>
        </header>
        <form onSubmit={save} className="disappearing-form">
          <p className="disappearing-note">
            <Palette size={15} />
            <span>These preferences apply only to your view of this conversation.</span>
          </p>

          <label className="privacy-row">
            <span>Chat wallpaper</span>
            <select value={wallpaper} onChange={(e) => setWallpaper(e.target.value)}>
              {WALLPAPERS.map((w) => <option key={w.id} value={w.id}>{w.label}</option>)}
            </select>
          </label>

          <label className="privacy-row">
            <span>Background color</span>
            <select value={backgroundColor} onChange={(e) => setBackgroundColor(e.target.value)}>
              {COLORS.map((c) => <option key={c.label} value={c.value}>{c.label}</option>)}
            </select>
          </label>

          <label className="privacy-row">
            <span>Message bubble style</span>
            <select value={bubbleStyle} onChange={(e) => setBubbleStyle(e.target.value)}>
              <option value="rounded">Rounded</option>
              <option value="compact">Compact</option>
              <option value="classic">Classic</option>
            </select>
          </label>

          <label className="privacy-row">
            <span>Font size</span>
            <select value={fontSize} onChange={(e) => setFontSize(e.target.value)}>
              <option value="small">Small</option>
              <option value="medium">Medium</option>
              <option value="large">Large</option>
            </select>
          </label>

          <label className="privacy-row toggle-row">
            <span>
              <b>Chat notifications</b>
              <small>Receive notifications for new messages in this chat.</small>
            </span>
            <input
              type="checkbox"
              checked={notificationsEnabled}
              onChange={(e) => setNotificationsEnabled(e.target.checked)}
            />
          </label>

          {error && <p className="form-error" role="alert">{error}</p>}

          <footer>
            <button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button>
            <button type="submit" className="primary-button" disabled={busy}>
              {busy ? "Saving…" : "Save preferences"}
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}
