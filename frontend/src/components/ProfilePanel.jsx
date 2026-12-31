import { useEffect, useState } from "react";
import { Ban, Download, FileText, Image, Link2, Lock, Palette, ShieldCheck, Timer, Unlock, Users, X } from "lucide-react";
import Avatar from "./Avatar";
import api from "../api";
import ChatCustomizationDialog from "./ChatCustomizationDialog";
import DisappearingMessagesDialog, { formatDisappearingLabel } from "./DisappearingMessagesDialog";
import E2EESecurityDialog from "./E2EESecurityDialog";

function formatSize(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatIST(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

async function downloadFile(attachment) {
  const { data } = await api.get(`/attachments/${attachment.id}/download`, { responseType: "blob" });
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = attachment.original_filename;
  link.click();
  URL.revokeObjectURL(url);
}

export default function ProfilePanel({ conversation, person, isOpen, onClose, onConversationUpdated, onPreferencesUpdated, onSharedThemeUpdated, onBlockChanged, onLockChanged }) {
  const [attachments, setAttachments] = useState([]);
  const [mediaFilter, setMediaFilter] = useState("all");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [disappearingOpen, setDisappearingOpen] = useState(false);
  const [customOpen, setCustomOpen] = useState(false);
  const [disappearingBusy, setDisappearingBusy] = useState(false);
  const [blockConfirmOpen, setBlockConfirmOpen] = useState(false);
  const [blockBusy, setBlockBusy] = useState(false);
  const [lockOpen, setLockOpen] = useState(false);
  const [e2eeOpen, setE2eeOpen] = useState(false);
  const [lockPin, setLockPin] = useState("");
  const [lockBusy, setLockBusy] = useState(false);
  const [lockError, setLockError] = useState("");
  const isGroup = (conversation?.conversation_type || conversation?.type) === "group";
  const members = conversation?.participant_details || [];
  const disappearingDuration = conversation?.disappearing_duration_seconds || 0;
  const disappearingEnabled = disappearingDuration > 0;

  const toggleDisappearing24h = async () => {
    if (!conversation?.id || disappearingBusy) return;
    setDisappearingBusy(true);
    setError("");
    const nextDuration = disappearingEnabled ? 0 : 86400;
    try {
      const { data } = await api.put(`/conversations/${conversation.id}/disappearing-messages`, {
        duration_seconds: nextDuration,
      });
      onConversationUpdated?.(data);
    } catch (err) {
      setError(err.response?.data?.detail?.message || "Could not update disappearing messages.");
    } finally {
      setDisappearingBusy(false);
    }
  };

  useEffect(() => {
    let active = true;
    if (!isOpen || !conversation?.id) return undefined;
    setLoading(true);
    setError("");
    api.get(`/messages/${conversation.id}/attachments`)
      .then(({ data }) => { if (active) setAttachments(data.items || []); })
      .catch(() => { if (active) setError("Shared files could not be loaded."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [conversation?.id, isOpen]);

  return (
    <>
      <div className={isOpen ? "profile-backdrop visible" : "profile-backdrop"} onClick={onClose} aria-hidden="true" />
      <aside className={isOpen ? "profile-panel open" : "profile-panel"} aria-label="Conversation details">
        <header className="profile-panel-header"><span>Chat details</span><button type="button" onClick={onClose} aria-label="Close chat details"><X size={18} /></button></header>
        <div className="profile-card">
          {isGroup ? <div className="avatar profile-large group-avatar"><Users size={26} /></div> : <Avatar person={person} className="profile-large" />}
          <h2>{isGroup ? conversation.group_name || "Unnamed group" : person?.full_name || "Unavailable user"}</h2>
          {!isGroup && <p>@{person?.username || "unknown"}</p>}
          <span className={person?.status === "online" ? "profile-status online" : "profile-status"}>{isGroup ? `${members.length} members` : person?.status === "online" ? "Online" : "Offline"}</span>
        </div>
        {isGroup && (
          <section className="profile-section">
            <h3>Members <span>{members.length}</span></h3>
            {members.map((member) => <div className="member-row" key={member.id}><Avatar person={member} className="tiny" /><span><b>{member.full_name}</b><small>@{member.username}</small></span></div>)}
            {members.length === 0 && <p className="quiet-empty">Member details unavailable</p>}
          </section>
        )}
        {isGroup && (
          <section className="profile-section about-section">
            <h3>Group information</h3>
            <p>{conversation.description || "A private group conversation."}</p>
            {conversation.created_at && <small>Created {formatIST(conversation.created_at)} IST</small>}
          </section>
        )}
        {!isGroup && (
          <section className="profile-section about-section">
            <h3>About</h3>
            <p>{person?.about || "No status message has been added."}</p>
            {person?.last_seen && person.status !== "online" && <small>Last seen {new Date(person.last_seen).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</small>}
          </section>
        )}
        <section className="profile-section privacy-section">
          <h3>Disappearing messages</h3>
          <div className="disappearing-summary-row">
            <span>
              <Timer size={15} />
              <b>{disappearingEnabled ? `ON (${formatDisappearingLabel(disappearingDuration)})` : "OFF"}</b>
            </span>
            <div className="disappearing-actions">
              <button
                type="button"
                role="switch"
                aria-checked={disappearingEnabled}
                aria-label="Toggle 24-hour disappearing messages"
                className={`disappearing-toggle-btn ${disappearingEnabled ? "on" : "off"}`}
                disabled={disappearingBusy}
                onClick={toggleDisappearing24h}
              >
                {disappearingBusy ? "Saving…" : disappearingEnabled ? "ON" : "OFF"}
              </button>
              <button type="button" className="secondary-button" disabled={disappearingBusy} onClick={() => setDisappearingOpen(true)}>
                Configure
              </button>
            </div>
          </div>
          <small className="privacy-subnote">
            Messages sent in this conversation will disappear after 24 hours when enabled. Existing messages are unchanged.
          </small>
        </section>
        <section className="profile-section privacy-section">
          <h3>Chat customization</h3>
          <div className="disappearing-summary-row">
            <span>
              <Palette size={15} />
              <b>{conversation?.preferences?.wallpaper && conversation.preferences.wallpaper !== "default" ? conversation.preferences.wallpaper : "Default theme"}</b>
            </span>
            <button type="button" className="secondary-button" onClick={() => setCustomOpen(true)}>
              Customize
            </button>
          </div>
          <small className="privacy-subnote">
            Wallpaper, bubble style, font size, and notification preferences for your view only.
          </small>
        </section>
        <section className="profile-section privacy-section">
          <h3>Chat lock</h3>
          <div className="disappearing-summary-row">
            <span>
              {conversation?.is_locked ? <Lock size={15} /> : <Unlock size={15} />}
              <b>{conversation?.is_locked ? "Locked" : "Unlocked"}</b>
            </span>
            <button
              type="button"
              className="secondary-button"
              onClick={() => { setLockPin(""); setLockError(""); setLockOpen(true); }}
            >
              {conversation?.is_locked ? "Remove lock" : "Lock chat"}
            </button>
          </div>
          <small className="privacy-subnote">
            Protect this conversation with a 4–8 digit PIN (stored securely as a bcrypt hash on the server).
          </small>
        </section>
        <section className="profile-section privacy-section">
          <h3>Encryption &amp; security</h3>
          <div className="disappearing-summary-row">
            <span>
              <ShieldCheck size={15} />
              <b>Device security code</b>
            </span>
            <button type="button" className="secondary-button" onClick={() => setE2eeOpen(true)}>
              Verify
            </button>
          </div>
          <small className="privacy-subnote">
            View this device&apos;s ECDH P-256 public fingerprint{!isGroup && person ? ` and ${person.full_name || person.username}'s registered devices` : ""}.
          </small>
        </section>
        {!isGroup && person && (
          <section className="profile-section privacy-section">
            <h3>Privacy & blocking</h3>
            {conversation?.is_blocked_by_me ? (
              <button
                type="button"
                className="secondary-button block-action-btn"
                disabled={blockBusy}
                onClick={async () => {
                  setBlockBusy(true);
                  setError("");
                  try {
                    await api.delete(`/blocks/${person.id}`);
                    onBlockChanged?.({ is_blocked_by_me: false });
                  } catch {
                    setError("Could not unblock user.");
                  } finally {
                    setBlockBusy(false);
                  }
                }}
              >
                <ShieldCheck size={15} /> {blockBusy ? "Unblocking…" : `Unblock ${person.full_name || person.username}`}
              </button>
            ) : (
              <button
                type="button"
                className="secondary-button danger-action block-action-btn"
                disabled={blockBusy}
                onClick={() => setBlockConfirmOpen(true)}
              >
                <Ban size={15} /> Block {person.full_name || person.username}
              </button>
            )}
          </section>
        )}
        <section className="profile-section shared-section">
          <h3>Shared media &amp; files <span>{attachments.length}</span></h3>
          <div className="media-filter-tabs">
            {["all", "media", "files"].map((tab) => (
              <button
                key={tab}
                type="button"
                className={mediaFilter === tab ? "active" : ""}
                onClick={() => setMediaFilter(tab)}
              >
                {tab === "all" ? "All" : tab === "media" ? "Media" : "Files"}
              </button>
            ))}
          </div>
          {loading && <div className="skeleton-list"><i /><i /><i /></div>}
          {error && <p className="attachment-error">{error}</p>}
          {!loading && !error && attachments
            .filter((att) => {
              if (mediaFilter === "media") return /^(image|video|audio)\//.test(att.mime_type || "");
              if (mediaFilter === "files") return !/^(image|video|audio)\//.test(att.mime_type || "");
              return true;
            })
            .map((attachment) => (
            <button type="button" className="shared-file" key={attachment.id} onClick={() => downloadFile(attachment).catch(() => setError("Download failed. Please try again."))}>
              <span className="file-icon">{attachment.mime_type?.startsWith("image/") ? <Image size={18} /> : <FileText size={18} />}</span>
              <span><b>{attachment.original_filename}</b><small>{formatSize(attachment.file_size)}{attachment.uploaded_at ? ` · ${formatIST(attachment.uploaded_at)} IST` : ""}</small></span>
              <Download size={15} />
            </button>
          ))}
          {!loading && !error && attachments.length === 0 && <div className="shared-empty"><Link2 size={17} /><span>No files shared yet</span></div>}
        </section>
      </aside>
      {customOpen && conversation && (
        <ChatCustomizationDialog
          conversation={conversation}
          onClose={() => setCustomOpen(false)}
          onSaved={(prefs) => onPreferencesUpdated?.(prefs)}
          onSharedThemeSaved={(data) => onSharedThemeUpdated?.(data)}
        />
      )}
      {disappearingOpen && conversation && (
        <DisappearingMessagesDialog
          conversation={conversation}
          onClose={() => setDisappearingOpen(false)}
          onUpdated={(data) => onConversationUpdated?.(data)}
        />
      )}
      {lockOpen && conversation && (
        <div className="modal-backdrop" role="presentation" onClick={lockBusy ? undefined : () => setLockOpen(false)}>
          <section className="group-modal" role="dialog" aria-modal="true" aria-labelledby="lock-modal-title" onClick={(e) => e.stopPropagation()}>
            <header>
              <div>
                <span className="eyebrow">CHAT LOCK</span>
                <h2 id="lock-modal-title">{conversation.is_locked ? "Remove chat lock" : "Lock this conversation"}</h2>
              </div>
              <button type="button" className="icon-button" disabled={lockBusy} onClick={() => setLockOpen(false)} aria-label="Close chat lock">
                <X size={18} />
              </button>
            </header>
            <form
              className="disappearing-form"
              onSubmit={async (e) => {
                e.preventDefault();
                if (!/^\d{4,8}$/.test(lockPin)) {
                  setLockError("PIN must be 4 to 8 digits.");
                  return;
                }
                setLockBusy(true);
                setLockError("");
                try {
                  if (conversation.is_locked) {
                    await api.post(`/conversations/${conversation.id}/unlock`, { pin: lockPin, remove_lock: true });
                    onLockChanged?.({ is_locked: false });
                  } else {
                    await api.post(`/conversations/${conversation.id}/lock`, { pin: lockPin });
                    onLockChanged?.({ is_locked: true });
                  }
                  setLockOpen(false);
                } catch (err) {
                  setLockError(err?.response?.data?.detail?.message || "Could not update chat lock.");
                } finally {
                  setLockBusy(false);
                }
              }}
            >
              <p className="disappearing-note">
                <Lock size={15} />
                <span>
                  {conversation.is_locked
                    ? "Enter your current PIN to remove the lock from this conversation."
                    : "Choose a 4–8 digit PIN. The chat preview will be hidden until unlocked."}
                </span>
              </p>
              <label className="privacy-row">
                <span>PIN (4–8 digits)</span>
                <input
                  type="password"
                  inputMode="numeric"
                  pattern="\d{4,8}"
                  maxLength={8}
                  required
                  autoFocus
                  value={lockPin}
                  onChange={(e) => setLockPin(e.target.value.replace(/\D/g, ""))}
                  placeholder="Enter PIN"
                />
              </label>
              {lockError && <p className="form-error" role="alert">{lockError}</p>}
              <footer>
                <button type="button" className="secondary-button" disabled={lockBusy} onClick={() => setLockOpen(false)}>Cancel</button>
                <button type="submit" className="primary-button" disabled={lockBusy}>
                  {lockBusy ? "Saving…" : conversation.is_locked ? "Remove lock" : "Lock chat"}
                </button>
              </footer>
            </form>
          </section>
        </div>
      )}
      {e2eeOpen && (
        <E2EESecurityDialog
          peer={isGroup ? null : person}
          onClose={() => setE2eeOpen(false)}
        />
      )}
      {blockConfirmOpen && person && (
        <div className="modal-backdrop" role="presentation" onClick={blockBusy ? undefined : () => setBlockConfirmOpen(false)}>
          <section className="group-modal" role="dialog" aria-modal="true" aria-labelledby="block-confirm-title" onClick={(e) => e.stopPropagation()}>
            <header>
              <div>
                <span className="eyebrow">CONFIRM ACTION</span>
                <h2 id="block-confirm-title">Block {person.full_name || person.username}?</h2>
              </div>
              <button type="button" className="icon-button" disabled={blockBusy} onClick={() => setBlockConfirmOpen(false)} aria-label="Close confirmation">
                <X size={18} />
              </button>
            </header>
            <p className="disappearing-note">
              Blocked users cannot send you messages or start new chats with you. Existing conversation history will be preserved.
            </p>
            <footer>
              <button type="button" className="secondary-button" disabled={blockBusy} onClick={() => setBlockConfirmOpen(false)}>Cancel</button>
              <button
                type="button"
                className="primary-button danger-btn"
                disabled={blockBusy}
                onClick={async () => {
                  setBlockBusy(true);
                  setError("");
                  try {
                    await api.post(`/blocks/${person.id}`);
                    onBlockChanged?.({ is_blocked_by_me: true });
                    setBlockConfirmOpen(false);
                  } catch {
                    setError("Could not block user.");
                  } finally {
                    setBlockBusy(false);
                  }
                }}
              >
                {blockBusy ? "Blocking…" : "Block user"}
              </button>
            </footer>
          </section>
        </div>
      )}
    </>
  );
}
