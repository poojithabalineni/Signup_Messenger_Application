import { useEffect, useState } from "react";
import { ImagePlus, Trash2, Upload, X } from "lucide-react";
import api from "../api";
import Avatar from "./Avatar";

export default function ProfileSettingsDialog({ user, onClose, onUpdated }) {
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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
