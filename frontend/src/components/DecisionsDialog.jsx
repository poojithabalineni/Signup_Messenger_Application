import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Plus, Vote, X } from "lucide-react";
import api from "../api";

export default function DecisionsDialog({ conversation, onClose }) {
  const [proposals, setProposals] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [optionsText, setOptionsText] = useState("");
  const [isAnonymous, setIsAnonymous] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await api.get(`/conversations/${conversation.id}/proposals`);
      setProposals(data.items || []);
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not load proposals.");
    } finally {
      setLoading(false);
    }
  }, [conversation.id]);

  useEffect(() => {
    load();
  }, [load]);

  const createProposal = async (e) => {
    e.preventDefault();
    const options = optionsText.split("\n").map((s) => s.trim()).filter(Boolean);
    if (options.length < 2) {
      setError("Enter at least two options (one per line).");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api.post(`/conversations/${conversation.id}/proposals`, {
        title: title.trim(),
        description: description.trim() || null,
        options,
        voting_mode: "single",
        is_anonymous: isAnonymous,
      });
      setTitle("");
      setDescription("");
      setOptionsText("");
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not create proposal.");
    } finally {
      setBusy(false);
    }
  };

  const vote = async (proposalId, optionId) => {
    try {
      const { data } = await api.post(`/proposals/${proposalId}/votes`, { option_ids: [optionId] });
      setProposals((curr) => curr.map((p) => (p.id === data.id ? data : p)));
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not cast vote.");
    }
  };

  const closeProposal = async (proposalId) => {
    try {
      const { data } = await api.post(`/proposals/${proposalId}/close`);
      setProposals((curr) => curr.map((p) => (p.id === data.id ? data : p)));
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not close proposal.");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="dec-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">GROUP DECISION ENGINE</span>
            <h2 id="dec-title"><Vote size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Decisions &amp; Proposals</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close decisions"><X size={18} /></button>
        </header>
        {error && <p className="form-error" role="alert">{error}</p>}
        <form onSubmit={createProposal} className="edit-profile-form" style={{ borderTop: "none", paddingTop: 0 }}>
          <input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Proposal question or title" />
          <input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Context (optional)" />
          <textarea rows={3} required value={optionsText} onChange={(e) => setOptionsText(e.target.value)} placeholder={"Option 1\nOption 2\nOption 3"} />
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <label style={{ flexDirection: "row", alignItems: "center", gap: 6, fontSize: 12 }}>
              <input type="checkbox" checked={isAnonymous} onChange={(e) => setIsAnonymous(e.target.checked)} /> Anonymous voting
            </label>
            <button type="submit" className="primary-button" disabled={busy}><Plus size={14} /> Create</button>
          </div>
        </form>
        <div className="pinned-list">
          {loading ? <p className="quiet-empty">Loading proposals…</p> : proposals.length === 0 ? (
            <p className="quiet-empty">No proposals yet.</p>
          ) : proposals.map((p) => (
            <div key={p.id} className="pinned-item" style={{ flexDirection: "column", alignItems: "stretch" }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <strong>{p.title}</strong>
                <small>{p.status.toUpperCase()}{p.is_anonymous ? " · Anonymous" : ""}</small>
              </div>
              {p.description && <small style={{ opacity: 0.78 }}>{p.description}</small>}
              <div style={{ display: "flex", flexDirection: "column", gap: 6, marginTop: 6 }}>
                {p.options.map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    disabled={p.status !== "open"}
                    className={`secondary-button ${p.my_votes?.includes(opt.id) ? "active" : ""}`}
                    style={{ display: "flex", justifyContent: "space-between" }}
                    onClick={() => vote(p.id, opt.id)}
                  >
                    <span>{opt.label}</span>
                    <b>{opt.vote_count}</b>
                  </button>
                ))}
              </div>
              {p.decision_record ? (
                <small style={{ color: "#10b981", marginTop: 4 }}>
                  <CheckCircle2 size={12} style={{ verticalAlign: "middle", marginRight: 4 }} />
                  {p.decision_record.summary}
                </small>
              ) : (
                <div style={{ textAlign: "right", marginTop: 4 }}>
                  <button type="button" className="secondary-button" onClick={() => closeProposal(p.id)}>Close &amp; record decision</button>
                </div>
              )}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
