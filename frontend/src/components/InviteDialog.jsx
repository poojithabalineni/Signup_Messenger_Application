import { useCallback, useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Mail, RotateCw, Trash2, UserPlus, X } from "lucide-react";
import api from "../api";

export default function InviteDialog({ onClose }) {
  const [items, setItems] = useState([]);
  const [email, setEmail] = useState("");
  const [note, setNote] = useState("");
  const [expiresHours, setExpiresHours] = useState(72);
  const [busy, setBusy] = useState(false);
  const [retryingId, setRetryingId] = useState("");
  const [success, setSuccess] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/invites/");
      setItems(data.items || []);
    } catch {
      setError("Could not load invitations.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const sendInvite = async (e) => {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      const { data } = await api.post("/invites/", {
        email: email.trim(),
        note: note.trim() || null,
        expires_hours: Number(expiresHours),
      });
      if (data.email_sent) {
        setSuccess(`Submitted to mail server for delivery to ${data.email}. If not in Inbox, ask the recipient to check Spam/Junk.`);
        setEmail("");
        setNote("");
      } else {
        setError(data.email_error || "Invitation was saved, but email delivery failed. Click Retry below.");
      }
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not send invitation.");
    } finally {
      setBusy(false);
    }
  };

  const retry = async (id) => {
    setRetryingId(id);
    setError("");
    setSuccess("");
    try {
      const { data } = await api.post(`/invites/${id}/resend`);
      if (data.email_sent) {
        setSuccess(`Invitation email resent to ${data.email}.`);
      } else {
        setError(data.email_error || "Email delivery failed again. Check SMTP settings.");
      }
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not resend invitation.");
    } finally {
      setRetryingId("");
    }
  };

  const revoke = async (id) => {
    try {
      await api.delete(`/invites/${id}`);
      await load();
    } catch {
      setError("Could not revoke invitation.");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="inv-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">EMAIL INVITATIONS</span>
            <h2 id="inv-title"><UserPlus size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Invite Users</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close invite dialog"><X size={18} /></button>
        </header>

        {success && (
          <p role="status" style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13, color: "#00a884", margin: 0 }}>
            <CheckCircle2 size={15} /> {success}
          </p>
        )}
        {error && (
          <p className="form-error" role="alert" style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <AlertCircle size={15} /> {error}
          </p>
        )}

        <form onSubmit={sendInvite} className="edit-profile-form" style={{ borderTop: "none", paddingTop: 0 }}>
          <input
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="Recipient email address"
            type="email"
            required
          />
          <div style={{ display: "flex", gap: 8 }}>
            <input
              style={{ flex: 1 }}
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Personal invitation note (optional)"
              maxLength={200}
            />
            <select value={expiresHours} onChange={(e) => setExpiresHours(Number(e.target.value))}>
              <option value={24}>24h</option>
              <option value={72}>3 days</option>
              <option value={168}>7 days</option>
            </select>
          </div>
          <button type="submit" className="primary-button" disabled={busy || !email.trim()}>
            <Mail size={15} /> {busy ? "Sending invitation…" : "Send invitation email"}
          </button>
        </form>

        <div className="pinned-list">
          {items.length === 0 ? (
            <p className="quiet-empty">No invitations sent yet. Enter an email above to invite someone automatically.</p>
          ) : items.map((inv) => (
            <div key={inv.id} className="pinned-item">
              <div className="pinned-item-body">
                <strong>
                  {inv.email || inv.code}{" "}
                  <small style={{ opacity: 0.72 }}>· {inv.status.toUpperCase()}</small>
                </strong>
                <small style={{ color: inv.email_sent ? "#00a884" : inv.email_error ? "#f87171" : "inherit" }}>
                  {inv.email_sent
                    ? `Email sent ${new Date(inv.email_sent_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST`
                    : inv.email_error
                      ? `Delivery failed: ${inv.email_error}`
                      : "Pending delivery"}
                </small>
                {inv.note && <small>Note: {inv.note}</small>}
                <small>Expires {new Date(inv.expires_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</small>
              </div>
              <div style={{ display: "flex", gap: 4 }}>
                {inv.status === "pending" && (
                  <>
                    <button
                      type="button"
                      className="icon-button"
                      disabled={retryingId === inv.id}
                      onClick={() => retry(inv.id)}
                      title={inv.email_sent ? "Resend invitation email" : "Retry email delivery"}
                      aria-label="Retry sending invitation email"
                    >
                      <RotateCw size={15} className={retryingId === inv.id ? "spin" : ""} />
                    </button>
                    <button type="button" className="icon-button" onClick={() => revoke(inv.id)} title="Revoke" aria-label="Revoke invite">
                      <Trash2 size={15} />
                    </button>
                  </>
                )}
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
