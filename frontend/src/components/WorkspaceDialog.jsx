import { useCallback, useEffect, useState } from "react";
import { FolderKanban, Plus, Trash2, X } from "lucide-react";
import api from "../api";

export default function WorkspaceDialog({ conversation, onClose }) {
  const [workspace, setWorkspace] = useState(null);
  const [items, setItems] = useState([]);
  const [activity, setActivity] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [itemTitle, setItemTitle] = useState("");
  const [itemType, setItemType] = useState("note");
  const [itemContent, setItemContent] = useState("");
  const [itemUrl, setItemUrl] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await api.get(`/conversations/${conversation.id}/workspace`);
      setWorkspace(data.workspace);
      setItems(data.items || []);
      setActivity(data.activity || []);
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not load workspace.");
    } finally {
      setLoading(false);
    }
  }, [conversation.id]);

  useEffect(() => {
    load();
  }, [load]);

  const createWorkspace = async (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api.post(`/conversations/${conversation.id}/workspace`, { title: title.trim(), description: description.trim() || null });
      setTitle("");
      setDescription("");
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not create workspace.");
    } finally {
      setBusy(false);
    }
  };

  const addItem = async (e) => {
    e.preventDefault();
    if (!workspace || !itemTitle.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api.post(`/workspaces/${workspace.id}/items`, {
        item_type: itemType,
        title: itemTitle.trim(),
        content: itemContent.trim() || null,
        url: itemType === "link" ? itemUrl.trim() || null : null,
      });
      setItemTitle("");
      setItemContent("");
      setItemUrl("");
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not add workspace item.");
    } finally {
      setBusy(false);
    }
  };

  const removeItem = async (itemId) => {
    if (!workspace) return;
    try {
      await api.delete(`/workspaces/${workspace.id}/items/${itemId}`);
      setItems((curr) => curr.filter((i) => i.id !== itemId));
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not delete item.");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="ws-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">SHARED CHAT WORKSPACE</span>
            <h2 id="ws-title"><FolderKanban size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />{workspace?.title || "Workspace"}</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close workspace"><X size={18} /></button>
        </header>
        {error && <p className="form-error" role="alert">{error}</p>}
        {loading ? (
          <p className="quiet-empty">Loading workspace…</p>
        ) : !workspace ? (
          <form onSubmit={createWorkspace} className="edit-profile-form" style={{ borderTop: "none" }}>
            <p className="account-extra-hint">Organize notes, links, documents, and milestones for this conversation.</p>
            <label><span>Workspace title</span><input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g., Project Launch" /></label>
            <label><span>Description</span><input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Optional description" /></label>
            <button type="submit" className="primary-button" disabled={busy}>{busy ? "Creating…" : "Create workspace"}</button>
          </form>
        ) : (
          <div className="my-profile-body">
            {workspace.description && <p className="account-extra-hint">{workspace.description}</p>}
            <form onSubmit={addItem} className="edit-profile-form" style={{ borderTop: "none", paddingTop: 0 }}>
              <div style={{ display: "flex", gap: 8 }}>
                <select value={itemType} onChange={(e) => setItemType(e.target.value)}>
                  <option value="note">Note</option>
                  <option value="link">Link</option>
                  <option value="document">Document</option>
                  <option value="milestone">Milestone</option>
                </select>
                <input style={{ flex: 1 }} required value={itemTitle} onChange={(e) => setItemTitle(e.target.value)} placeholder="Item title" />
              </div>
              {itemType === "link" && <input value={itemUrl} onChange={(e) => setItemUrl(e.target.value)} placeholder="https://example.com" />}
              <textarea rows={2} value={itemContent} onChange={(e) => setItemContent(e.target.value)} placeholder="Details (optional)" />
              <button type="submit" className="primary-button" disabled={busy}><Plus size={14} /> Add item</button>
            </form>
            <div className="pinned-list">
              {items.length === 0 ? <p className="quiet-empty">No workspace items yet.</p> : items.map((item) => (
                <div key={item.id} className="pinned-item">
                  <div className="pinned-item-body">
                    <strong>[{item.item_type}] {item.title}</strong>
                    {item.content && <p>{item.content}</p>}
                    {item.url && <small><a href={item.url} target="_blank" rel="noreferrer">{item.url}</a></small>}
                  </div>
                  <button type="button" className="icon-button" onClick={() => removeItem(item.id)} aria-label="Delete item"><Trash2 size={15} /></button>
                </div>
              ))}
            </div>
            {activity.length > 0 && (
              <div className="account-extra-section">
                <div className="account-extra-header"><span>Recent activity</span></div>
                {activity.slice(0, 4).map((a) => <small key={a.id} style={{ display: "block", opacity: 0.75 }}>{a.summary}</small>)}
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
