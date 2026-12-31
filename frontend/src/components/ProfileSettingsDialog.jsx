import { useEffect, useRef, useState } from "react";
import { Ban, Check, ImagePlus, KeyRound, Lock, Save, ShieldAlert, Trash2, Upload, User, X } from "lucide-react";
import api from "../api";
import Avatar from "./Avatar";
import ProfilePictureCropper from "./ProfilePictureCropper";

function formatMemberSince(value) {
  if (!value) return "Recently joined";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
  }).format(new Date(value));
}

export default function ProfileSettingsDialog({ user, onClose, onUpdated }) {
  const [tab, setTab] = useState("profile");
  const [profile, setProfile] = useState(user);
  const [fullName, setFullName] = useState(user?.full_name || "");
  const [username, setUsername] = useState(user?.username || "");
  const [about, setAbout] = useState(user?.about || "");
  const [profileBusy, setProfileBusy] = useState(false);

  const [file, setFile] = useState(null);
  const [rawFile, setRawFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [photoProgress, setPhotoProgress] = useState(0);
  const [busy, setBusy] = useState(false);
  const fileInputRef = useRef(null);

  const [privacy, setPrivacy] = useState({
    last_seen_visibility: "everyone",
    online_status_visibility: "everyone",
    profile_picture_visibility: "everyone",
    read_receipts_enabled: true,
  });
  const [privacyBusy, setPrivacyBusy] = useState(false);

  const [recoveryCount, setRecoveryCount] = useState(null);
  const [recoveryCodes, setRecoveryCodes] = useState([]);
  const [recoveryBusy, setRecoveryBusy] = useState(false);
  const [sessions, setSessions] = useState([]);
  const [sessionsBusy, setSessionsBusy] = useState(false);
  const [securityDashboard, setSecurityDashboard] = useState(null);
  const [blockedUsers, setBlockedUsers] = useState([]);
  const [unblockBusyId, setUnblockBusyId] = useState("");

  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    api.get("/users/me")
      .then(({ data }) => {
        setProfile(data);
        setFullName(data.full_name || "");
        setUsername(data.username || "");
        setAbout(data.about || "");
      })
      .catch(() => {});
    api.get("/users/me/privacy")
      .then(({ data }) => setPrivacy(data))
      .catch(() => {});
    api.get("/users/me/recovery-codes/status")
      .then(({ data }) => setRecoveryCount(data.remaining_count))
      .catch(() => {});
    api.get("/blocks/")
      .then(({ data }) => setBlockedUsers(data.items || []))
      .catch(() => {});
    api.get("/users/me/security")
      .then(({ data }) => {
        setSecurityDashboard(data);
        setSessions(data.sessions || []);
      })
      .catch(() => {
        api.get("/users/me/sessions")
          .then(({ data }) => setSessions(data.items || []))
          .catch(() => {});
      });
  }, []);

  useEffect(() => {
    if (!file) {
      setPreviewUrl("");
      return undefined;
    }
    const url = URL.createObjectURL(file);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const cancelPhotoSelection = () => {
    setFile(null);
    setRawFile(null);
    setPhotoProgress(0);
    if (fileInputRef.current) fileInputRef.current.value = "";
  };

  const savePhoto = async () => {
    if (!file) return;
    setBusy(true);
    setError("");
    setNotice("");
    setPhotoProgress(0);
    const form = new FormData();
    form.append("file", file);
    try {
      const { data } = await api.post("/users/me/profile-picture", form, {
        onUploadProgress: (progress) => {
          if (progress.total) setPhotoProgress(Math.round((progress.loaded * 100) / progress.total));
        },
      });
      setProfile(data);
      onUpdated(data);
      cancelPhotoSelection();
      setNotice("Profile picture updated.");
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "The profile picture could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  const removePhoto = async () => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const { data } = await api.delete("/users/me/profile-picture");
      setProfile(data);
      onUpdated(data);
      cancelPhotoSelection();
      setNotice("Profile picture removed.");
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "The profile picture could not be removed.");
    } finally {
      setBusy(false);
    }
  };

  const saveProfileInfo = async (event) => {
    event.preventDefault();
    setProfileBusy(true);
    setError("");
    setNotice("");
    try {
      const { data } = await api.put("/users/me", {
        full_name: fullName.trim(),
        username: username.trim(),
        about: about.trim(),
      });
      setProfile(data);
      onUpdated(data);
      setNotice("Profile details saved.");
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "Could not update profile details.");
    } finally {
      setProfileBusy(false);
    }
  };

  const savePrivacy = async (nextPrivacy) => {
    setPrivacyBusy(true);
    setError("");
    setNotice("");
    try {
      const { data } = await api.put("/users/me/privacy", nextPrivacy);
      setPrivacy(data);
      setNotice("Privacy settings updated.");
    } catch (requestError) {
      setError(requestError.response?.data?.detail?.message || "Could not update privacy settings.");
    } finally {
      setPrivacyBusy(false);
    }
  };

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

  return (
    <div className="modal-backdrop" role="presentation" onClick={busy || profileBusy ? undefined : onClose}>
      <section
        className="profile-settings-dialog my-profile-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-settings-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header>
          <div>
            <span className="eyebrow">MY PROFILE</span>
            <h2 id="profile-settings-title">{profile.full_name || "Account"}</h2>
          </div>
          <button type="button" className="icon-button" disabled={busy || profileBusy} onClick={onClose} aria-label="Close My Profile">
            <X size={18} />
          </button>
        </header>

        <nav className="profile-tabs" role="tablist" aria-label="Profile sections">
          <button type="button" role="tab" aria-selected={tab === "profile"} className={tab === "profile" ? "active" : ""} onClick={() => { setTab("profile"); setError(""); setNotice(""); }}>
            <User size={14} /> Profile
          </button>
          <button type="button" role="tab" aria-selected={tab === "privacy"} className={tab === "privacy" ? "active" : ""} onClick={() => { setTab("privacy"); setError(""); setNotice(""); }}>
            <Lock size={14} /> Privacy
          </button>
          <button type="button" role="tab" aria-selected={tab === "security"} className={tab === "security" ? "active" : ""} onClick={() => { setTab("security"); setError(""); setNotice(""); }}>
            <KeyRound size={14} /> Security
          </button>
        </nav>

        {error && <p className="form-error" role="alert">{error}</p>}
        {notice && <p className="form-success" role="status"><Check size={14} /> {notice}</p>}

        {tab === "profile" && (
          <div className="my-profile-body">
            <div className="profile-photo-editor">
              {previewUrl
                ? <div className="avatar profile-settings-avatar"><img src={previewUrl} alt="Selected profile picture preview" /></div>
                : <Avatar person={profile} className="profile-settings-avatar" />}
              <strong>{profile.full_name}</strong>
              <span>@{profile.username} · {profile.status === "online" ? "Online" : "Available"}</span>
              {profile.email && <small className="profile-meta-line">{profile.email}</small>}
              <small className="profile-meta-line">Member since {formatMemberSince(profile.created_at)}</small>
              <div className="photo-actions-row">
                <label className="secondary-button photo-select">
                  <ImagePlus size={15} /> {profile.profile_picture ? "Change photo" : "Upload photo"}
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                    disabled={busy}
                    onChange={(event) => {
                      const picked = event.target.files?.[0] || null;
                      if (picked) setRawFile(picked);
                      setError("");
                      setNotice("");
                    }}
                  />
                </label>
                {file && (
                  <>
                    <button type="button" className="primary-button" disabled={busy} onClick={savePhoto}>
                      <Upload size={14} /> {busy ? `${photoProgress}%` : "Save photo"}
                    </button>
                    <button type="button" className="secondary-button" disabled={busy} onClick={cancelPhotoSelection}>
                      Cancel
                    </button>
                  </>
                )}
                {profile.profile_picture && !file && (
                  <button type="button" className="remove-photo" disabled={busy} onClick={removePhoto}>
                    <Trash2 size={14} /> Remove
                  </button>
                )}
              </div>
              {busy && photoProgress > 0 && (
                <div className="upload-progress"><span>Uploading photo</span><progress max="100" value={photoProgress} /><b>{photoProgress}%</b></div>
              )}
              <small>JPG, JPEG, PNG, or WEBP · max 5 MB</small>
            </div>

            <form className="edit-profile-form" onSubmit={saveProfileInfo}>
              <label>
                <span>Full name</span>
                <input
                  type="text"
                  minLength={2}
                  maxLength={100}
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                />
              </label>
              <label>
                <span>Username</span>
                <input
                  type="text"
                  minLength={3}
                  maxLength={30}
                  pattern="^[A-Za-z0-9_.-]+$"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                />
              </label>
              <label>
                <span>About / Bio</span>
                <textarea
                  rows={2}
                  maxLength={300}
                  placeholder="Add a short bio or status message"
                  value={about}
                  onChange={(e) => setAbout(e.target.value)}
                />
              </label>
              <div className="dialog-actions">
                <button type="submit" className="primary-button" disabled={profileBusy}>
                  <Save size={14} /> {profileBusy ? "Saving…" : "Save profile"}
                </button>
              </div>
            </form>
          </div>
        )}

        {tab === "privacy" && (
          <div className="my-profile-body">
            <div className="privacy-grid">
              <label className="privacy-row">
                <span>Last seen visibility</span>
                <select
                  value={privacy.last_seen_visibility}
                  disabled={privacyBusy}
                  onChange={(e) => savePrivacy({ ...privacy, last_seen_visibility: e.target.value })}
                >
                  <option value="everyone">Everyone</option>
                  <option value="contacts">Contacts</option>
                  <option value="nobody">Nobody</option>
                </select>
              </label>
              <label className="privacy-row">
                <span>Online status visibility</span>
                <select
                  value={privacy.online_status_visibility}
                  disabled={privacyBusy}
                  onChange={(e) => savePrivacy({ ...privacy, online_status_visibility: e.target.value })}
                >
                  <option value="everyone">Everyone</option>
                  <option value="contacts">Contacts</option>
                  <option value="nobody">Nobody</option>
                </select>
              </label>
              <label className="privacy-row">
                <span>Profile picture visibility</span>
                <select
                  value={privacy.profile_picture_visibility}
                  disabled={privacyBusy}
                  onChange={(e) => savePrivacy({ ...privacy, profile_picture_visibility: e.target.value })}
                >
                  <option value="everyone">Everyone</option>
                  <option value="contacts">Contacts</option>
                  <option value="nobody">Nobody</option>
                </select>
              </label>
              <label className="privacy-row toggle-row">
                <span>
                  <b>Read receipts</b>
                  <small>If turned off, others won&apos;t see when you read their messages.</small>
                </span>
                <input
                  type="checkbox"
                  checked={Boolean(privacy.read_receipts_enabled)}
                  disabled={privacyBusy}
                  onChange={(e) => savePrivacy({ ...privacy, read_receipts_enabled: e.target.checked })}
                />
              </label>
            </div>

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
          </div>
        )}

        {tab === "security" && (
          <div className="my-profile-body">
            <div className="account-extra-section" style={{ borderTop: "none", marginTop: 0, paddingTop: 0 }}>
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
            <div className="account-extra-section">
              <div className="account-extra-header">
                <span>Active sessions</span>
                <small>{sessions.length} active</small>
              </div>
              {sessions.length === 0 ? (
                <p className="account-extra-hint">No active sessions found.</p>
              ) : (
                <div className="blocked-users-list">
                  {sessions.map((sess) => (
                    <div key={sess.id} className="blocked-user-row">
                      <span>
                        <strong>{sess.ip_address || "Unknown IP"}</strong>
                        <small>{(sess.user_agent || "Browser session").slice(0, 48)}</small>
                      </span>
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={sessionsBusy}
                        onClick={async () => {
                          setSessionsBusy(true);
                          try {
                            await api.delete(`/auth/sessions/${sess.id}`);
                            setSessions((curr) => curr.filter((s) => s.id !== sess.id));
                            setNotice("Session revoked.");
                          } catch {
                            setError("Could not revoke session.");
                          } finally {
                            setSessionsBusy(false);
                          }
                        }}
                      >
                        Revoke
                      </button>
                    </div>
                  ))}
                </div>
              )}
              {sessions.length > 1 && (
                <button
                  type="button"
                  className="remove-photo"
                  disabled={sessionsBusy}
                  onClick={async () => {
                    setSessionsBusy(true);
                    try {
                      await api.delete("/auth/sessions");
                      setSessions([]);
                      setNotice("All sessions signed out.");
                    } catch {
                      setError("Could not sign out all sessions.");
                    } finally {
                      setSessionsBusy(false);
                    }
                  }}
                >
                  Log out of all sessions
                </button>
              )}
            </div>
            {securityDashboard?.attachment_grants?.length > 0 && (
              <div className="account-extra-section">
                <div className="account-extra-header">
                  <span>Shared attachment access</span>
                  <small>{securityDashboard.attachment_grants.length} files</small>
                </div>
                <div className="blocked-users-list">
                  {securityDashboard.attachment_grants.slice(0, 6).map((grant) => (
                    <div key={grant.attachment_id} className="blocked-user-row">
                      <span>
                        <strong>{grant.original_filename}</strong>
                        <small>{grant.revoked ? "Access revoked" : "Active"}</small>
                      </span>
                      {!grant.revoked && (
                        <button
                          type="button"
                          className="secondary-button"
                          disabled={sessionsBusy}
                          onClick={async () => {
                            setSessionsBusy(true);
                            try {
                              await api.post(`/attachments/${grant.attachment_id}/revoke`);
                              setSecurityDashboard((curr) => curr ? {
                                ...curr,
                                attachment_grants: curr.attachment_grants.map((g) => g.attachment_id === grant.attachment_id ? { ...g, revoked: true } : g),
                              } : curr);
                              setNotice("Attachment access revoked.");
                            } catch {
                              setError("Could not revoke attachment.");
                            } finally {
                              setSessionsBusy(false);
                            }
                          }}
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
            {securityDashboard?.recent_activity?.length > 0 && (
              <div className="account-extra-section">
                <div className="account-extra-header">
                  <span>Recent security activity</span>
                </div>
                <div className="blocked-users-list">
                  {securityDashboard.recent_activity.slice(0, 5).map((act) => (
                    <div key={act.id} className="blocked-user-row">
                      <span>
                        <strong>{act.description}</strong>
                        <small>{act.event_type}</small>
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>
      {rawFile && (
        <ProfilePictureCropper
          file={rawFile}
          onConfirm={(croppedFile) => {
            setFile(croppedFile);
            setRawFile(null);
          }}
          onCancel={() => {
            setRawFile(null);
            if (fileInputRef.current) fileInputRef.current.value = "";
          }}
        />
      )}
    </div>
  );
}
