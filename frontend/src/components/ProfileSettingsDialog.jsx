import { useEffect, useState } from "react";
import { Ban, ImagePlus, KeyRound, ShieldAlert, Trash2, Upload, X } from "lucide-react";
import api from "../api";
import Avatar from "./Avatar";

export default function ProfileSettingsDialog({ user, onClose, onUpdated }) {
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [recoveryCount, setRecoveryCount] = useState(null);
  const [recoveryCodes, setRecoveryCodes] = useState([]);
  const [recoveryBusy, setRecoveryBusy] = useState(false);
  const [blockedUsers, setBlockedUsers] = useState([]);
  const [unblockBusyId, setUnblockBusyId] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    api.get("/users/me/recovery-codes/status")
      .then(({ data }) => setRecoveryCount(data.remaining_count))
      .catch(() => {});
    api.get("/blocks/")
      .then(({ data }) => setBlockedUsers(data.items || []))
      .catch(() => {});
  }, []);

  const unblock = async (blockedId) => {
    setUnblockBusyId(blockedId);
    setError("");
    setNotice("");
    try {
      await api.delete(`/blocks/${blockedId}`);
      setBlockedUsers((curr) => curr.filter((item) => item.blocked_id !== blockedId));
      setNotice("User unblocked.");
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "Could not unblock user.");
    } finally {
      setUnblockBusyId("");
    }
  };

  const generateRecoveryCodes = async () => {
    setRecoveryBusy(true);
    setError("");
    try {
      const { data } = await api.post("/users/me/recovery-codes/regenerate");
      setRecoveryCodes(data.codes || []);
      setRecoveryCount(data.remaining_count ?? 8);
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "Could not generate recovery codes.");
    } finally {
      setRecoveryBusy(false);
    }
  };

  useEffect(() => {
    if (!file) {
      setPreviewUrl("");
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const save = async () => {
    if (!file) return;
    setBusy(true);
    setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      const { data } = await api.post("/users/me/profile-picture", form);
      onUpdated(data);
      onClose();
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "The profile picture could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    setError("");
    try {
      const { data } = await api.delete("/users/me/profile-picture");
      onUpdated(data);
      onClose();
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "The profile picture could not be removed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={busy ? undefined : onClose}>
      <section
        className="profile-settings-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-settings-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header>
          <div><span className="eyebrow">YOUR ACCOUNT</span><h2 id="profile-settings-title">Profile photo</h2></div>
          <button type="button" className="icon-button" disabled={busy} onClick={onClose} aria-label="Close profile settings"><X size={18} /></button>
        </header>
        <div className="profile-photo-editor">
          {previewUrl
            ? <div className="avatar profile-settings-avatar"><img src={previewUrl} alt="Selected profile picture preview" /></div>
            : <Avatar person={user} className="profile-settings-avatar" />}
          <strong>{user.full_name}</strong>
          <span>@{user.username}</span>
          <label className="secondary-button photo-select">
            <ImagePlus size={16} /> Choose image
            <input
              type="file"
              accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
              disabled={busy}
              onChange={(event) => { setFile(event.target.files?.[0] || null); setError(""); }}
            />
          </label>
          <small>JPG, PNG, or WEBP · max 5 MB</small>
        </div>
        {error && <p className="form-error" role="alert">{error}</p>}
        {notice && <p className="form-success" role="status">{notice}</p>}
        <div className="account-extra-section">
          <div className="account-extra-header">
            <span><Ban size={15} /> Blocked users</span>
            <small>{blockedUsers.length} blocked</small>
          </div>
          {blockedUsers.length === 0 ? (
            <p className="account-extra-hint">You haven&apos;t blocked any users.</p>
          ) : (
            <div className="blocked-users-list">
              {blockedUsers.map((item) => (
                <div key={item.id} className="blocked-user-row">
                  <span>
                    <strong>{item.blocked_user?.full_name || "User"}</strong>
                    <small>@{item.blocked_user?.username || "unknown"}</small>
                  </span>
                  <button
                    type="button"
                    className="secondary-button"
                    disabled={unblockBusyId === item.blocked_id}
                    onClick={() => unblock(item.blocked_id)}
                  >
                    {unblockBusyId === item.blocked_id ? "Unblocking…" : "Unblock"}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
        <div className="account-extra-section">
          <div className="account-extra-header">
            <span><KeyRound size={15} /> Backup recovery codes</span>
            <small>{recoveryCount === null ? "" : `${recoveryCount} unused`}</small>
          </div>
          <p className="account-extra-hint">Use one-time backup codes in Account Recovery if you ever lose access.</p>
          <button type="button" className="secondary-button" disabled={recoveryBusy} onClick={generateRecoveryCodes}>
            <ShieldAlert size={14} /> {recoveryBusy ? "Generating…" : "Generate new recovery codes"}
          </button>
          {recoveryCodes.length > 0 && (
            <div className="recovery-codes-grid" role="region" aria-label="Generated backup recovery codes">
              {recoveryCodes.map((code) => <code key={code}>{code}</code>)}
            </div>
          )}
        </div>
        <footer>
          {user.profile_picture && <button type="button" className="remove-photo" disabled={busy} onClick={remove}><Trash2 size={15} /> Remove photo</button>}
          <div className="dialog-actions">
            <button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button>
            <button type="button" className="primary-button" disabled={busy || !file} onClick={save}><Upload size={15} /> {busy ? "Saving…" : "Save photo"}</button>
          </div>
        </footer>
      </section>
    </div>
  );
}
