import { useCallback, useEffect, useState } from "react";
import { Archive, Plus, Search, Trash2, X } from "lucide-react";
import api from "../api";

export default function VaultDialog({ onClose }) {
  const [items, setItems] = useState([]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [newCategory, setNewCategory] = useState("general");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const { data } = await api.get("/vault/items", {
        params: {
          q: query.trim() || undefined,
          category: category || undefined,
        },
      });
      setItems(data.items || []);
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not load vault.");
    } finally {
      setLoading(false);
    }
  }, [query, category]);

  useEffect(() => {
    load();
  }, [load]);

  const addItem = async (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    setError("");
    try {
      await api.post("/vault/items", {
        item_type: "note",
        title: title.trim(),
        content: content.trim() || null,
        category: newCategory.trim() || "general",
        tags: tagsText.split(",").map((t) => t.trim()).filter(Boolean),
      });
      setTitle("");
      setContent("");
      setTagsText("");
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not save vault item.");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (id) => {
    try {
      await api.delete(`/vault/items/${id}`);
      setItems((curr) => curr.filter((i) => i.id !== id));
    } catch {
      setError("Could not delete item.");
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="vault-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">PERSONAL KNOWLEDGE VAULT</span>
            <h2 id="vault-title"><Archive size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Knowledge Vault</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close vault"><X size={18} /></button>
        </header>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div style={{ display: "flex", gap: 8, marginBottom: 8 }}>
          <label className="message-search" style={{ flex: 1 }}>
            <Search size={14} />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search your vault…" />
          </label>
          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            <option value="general">General</option>
            <option value="work">Work</option>
            <option value="study">Study</option>
            <option value="personal">Personal</option>
          </select>
        </div>
        <form onSubmit={addItem} className="edit-profile-form" style={{ borderTop: "none", paddingTop: 0 }}>
          <input required value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Title" />
          <textarea rows={2} value={content} onChange={(e) => setContent(e.target.value)} placeholder="Note or snippet" />
          <div style={{ display: "flex", gap: 8 }}>
            <input style={{ flex: 1 }} value={tagsText} onChange={(e) => setTagsText(e.target.value)} placeholder="Tags (comma-separated)" />
            <select value={newCategory} onChange={(e) => setNewCategory(e.target.value)}>
              <option value="general">General</option>
              <option value="work">Work</option>
              <option value="study">Study</option>
              <option value="personal">Personal</option>
            </select>
            <button type="submit" className="primary-button" disabled={busy}><Plus size={14} /> Save</button>
          </div>
        </form>
        <div className="pinned-list">
          {loading ? <p className="quiet-empty">Loading vault…</p> : items.length === 0 ? (
            <p className="quiet-empty">No matching vault items.</p>
          ) : items.map((item) => (
            <div key={item.id} className="pinned-item">
              <div className="pinned-item-body">
                <strong>{item.title}</strong>
                {!item.source_available ? (
                  <small style={{ color: "#ef4444" }}>Source message was deleted or expired.</small>
                ) : item.content ? (
                  <p>{item.content}</p>
                ) : null}
                <small>{item.category}{item.tags?.length ? ` · ${item.tags.map((t) => `#${t}`).join(" ")}` : ""}</small>
              </div>
              <button type="button" className="icon-button" onClick={() => remove(item.id)} aria-label="Delete vault item"><Trash2 size={15} /></button>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
