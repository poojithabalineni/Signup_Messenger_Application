import { useState } from "react";
import { Palette, User, Users, X } from "lucide-react";
import api from "../api";

const WALLPAPERS = [
  { id: "default", label: "Default" },
  { id: "aurora", label: "Aurora" },
  { id: "ocean", label: "Ocean" },
  { id: "sunset", label: "Sunset" },
  { id: "midnight", label: "Midnight" },
  { id: "minimal", label: "Minimal" },
];

const FONTS = [
  { id: "default", label: "System Default" },
  { id: "aurora", label: "Aurora (Geometric)" },
  { id: "serif", label: "Classic Serif" },
  { id: "mono", label: "Monospace" },
  { id: "rounded", label: "Rounded Sans" },
];

const COLORS = [
  { label: "Theme default", value: "" },
  { label: "Soft slate", value: "#0f172a" },
  { label: "Deep teal", value: "#042f2e" },
  { label: "Warm sand", value: "#fef3c7" },
  { label: "Sky mist", value: "#e0f2fe" },
  { label: "Lavender", value: "#f3e8ff" },
];

const ACCENTS = [
  { label: "Default Accent", value: "" },
  { label: "Indigo", value: "#6366f1" },
  { label: "Emerald", value: "#10b981" },
  { label: "Rose", value: "#f43f5e" },
  { label: "Amber", value: "#f59e0b" },
  { label: "Cyan", value: "#06b6d4" },
];

export default function ChatCustomizationDialog({ conversation, onClose, onSaved, onSharedThemeSaved }) {
  const shared = conversation?.shared_theme || {};
  const prefs = conversation?.preferences || {};
  const [tab, setTab] = useState("shared"); // shared | personal

  // Shared conversation settings (synced to all participants via WebSocket)
  const [wallpaper, setWallpaper] = useState(shared.wallpaper || prefs.wallpaper || "default");
  const [backgroundColor, setBackgroundColor] = useState(shared.background_color || "");
  const [fontFamily, setFontFamily] = useState(shared.font_family || "default");
  const [bubbleStyle, setBubbleStyle] = useState(shared.bubble_style || prefs.bubble_style || "rounded");
  const [accentColor, setAccentColor] = useState(shared.accent_color || "");

  // Personal settings (private to this user)
  const [fontSize, setFontSize] = useState(prefs.font_size || "medium");
  const [notificationsEnabled, setNotificationsEnabled] = useState(prefs.notifications_enabled ?? true);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const save = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const [themeRes, prefRes] = await Promise.all([
        api.put(`/conversations/${conversation.id}/shared-theme`, {
          wallpaper,
          background_color: backgroundColor || null,
          font_family: fontFamily,
          bubble_style: bubbleStyle,
          accent_color: accentColor || null,
        }),
        api.put(`/conversations/${conversation.id}/preferences`, {
          font_size: fontSize,
          notifications_enabled: notificationsEnabled,
        }),
      ]);
      onSharedThemeSaved?.(themeRes.data);
      onSaved?.(prefRes.data);
      onClose();
    } catch (err) {
      setError(err.response?.data?.detail?.message || "Could not save chat customization.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={busy ? undefined : onClose}>
      <section className="group-modal" role="dialog" aria-modal="true" aria-labelledby="custom-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">CHAT CUSTOMIZATION</span>
            <h2 id="custom-title"><Palette size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Customize this chat</h2>
          </div>
          <button type="button" className="icon-button" disabled={busy} onClick={onClose} aria-label="Close chat customization">
            <X size={18} />
          </button>
        </header>

        <nav className="profile-tabs" role="tablist" aria-label="Customization scope">
          <button type="button" role="tab" aria-selected={tab === "shared"} className={tab === "shared" ? "active" : ""} onClick={() => setTab("shared")}>
            <Users size={14} /> Shared Theme (Everyone)
          </button>
          <button type="button" role="tab" aria-selected={tab === "personal"} className={tab === "personal" ? "active" : ""} onClick={() => setTab("personal")}>
            <User size={14} /> Personal (Only Me)
          </button>
        </nav>

        <form onSubmit={save} className="disappearing-form">
          {tab === "shared" ? (
            <>
              <p className="disappearing-note">
                <Users size={15} />
                <span>Shared settings update in real time for every participant in this conversation.</span>
              </p>

              <label className="privacy-row">
                <span>Chat theme / wallpaper</span>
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
                <span>Font style</span>
                <select value={fontFamily} onChange={(e) => setFontFamily(e.target.value)}>
                  {FONTS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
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
                <span>Accent color</span>
                <select value={accentColor} onChange={(e) => setAccentColor(e.target.value)}>
                  {ACCENTS.map((a) => <option key={a.label} value={a.value}>{a.label}</option>)}
                </select>
              </label>
            </>
          ) : (
            <>
              <p className="disappearing-note">
                <User size={15} />
                <span>Personal preferences affect only your own device and never change the other participant&apos;s view.</span>
              </p>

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
            </>
          )}

          {error && <p className="form-error" role="alert">{error}</p>}

          <footer>
            <button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button>
            <button type="submit" className="primary-button" disabled={busy}>
              {busy ? "Saving…" : "Save customization"}
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}
