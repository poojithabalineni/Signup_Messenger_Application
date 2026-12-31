import { useCallback, useEffect, useState } from "react";
import { Clock, FileText, Image, Link2, MessageSquare, Mic, Pin, Search, Users, Video, X } from "lucide-react";
import api from "../api";

const KINDS = [
  { id: "all", label: "All" },
  { id: "message", label: "Messages" },
  { id: "user", label: "Users" },
  { id: "group", label: "Groups" },
  { id: "image", label: "Images" },
  { id: "video", label: "Videos" },
  { id: "document", label: "Docs" },
  { id: "audio", label: "Audio" },
  { id: "link", label: "Links" },
  { id: "pinned", label: "Pinned" },
];

const HISTORY_KEY = "lan_global_search_history";

function readHistory() {
  try {
    const raw = localStorage.getItem(HISTORY_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export default function GlobalSearchDialog({ onClose, onSelectConversation, onSelectUser }) {
  const [q, setQ] = useState("");
  const [kind, setKind] = useState("all");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [history, setHistory] = useState(() => readHistory());

  const runSearch = useCallback(async (searchQuery, searchKind = kind) => {
    const trimmed = searchQuery.trim();
    if (!trimmed && searchKind === "all" && !dateFrom && !dateTo) {
      setResults(null);
      return;
    }
    setLoading(true);
    setError("");
    try {
      const params = { q: trimmed, kind: searchKind };
      if (dateFrom) params.date_from = new Date(`${dateFrom}T00:00:00`).toISOString();
      if (dateTo) params.date_to = new Date(`${dateTo}T23:59:59`).toISOString();
      const { data } = await api.get("/search/global", { params });
      setResults(data);
      if (trimmed) {
        const nextHist = [trimmed, ...history.filter((h) => h !== trimmed)].slice(0, 6);
        setHistory(nextHist);
        try { localStorage.setItem(HISTORY_KEY, JSON.stringify(nextHist)); } catch { /* ignore */ }
      }
    } catch {
      setError("Search failed. Please try again.");
    } finally {
      setLoading(false);
    }
  }, [kind, dateFrom, dateTo, history]);

  useEffect(() => {
    const t = setTimeout(() => {
      if (q.trim() || kind !== "all" || dateFrom || dateTo) {
        runSearch(q, kind);
      }
    }, 280);
    return () => clearTimeout(t);
  }, [q, kind, dateFrom, dateTo]); // eslint-disable-line react-hooks/exhaustive-deps

  const clearAll = () => {
    setQ("");
    setKind("all");
    setDateFrom("");
    setDateTo("");
    setResults(null);
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="gs-title" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 620 }}>
        <header>
          <div>
            <span className="eyebrow">GLOBAL SEARCH</span>
            <h2 id="gs-title"><Search size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Search Everything</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close global search"><X size={18} /></button>
        </header>

        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <label className="search-field" style={{ flex: 1, margin: 0 }}>
            <Search size={16} />
            <input
              autoFocus
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search messages, users, groups, files, links…"
            />
            {q && <button type="button" onClick={clearAll} aria-label="Clear search">×</button>}
          </label>
        </div>

        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
          {KINDS.map((k) => (
            <button
              key={k.id}
              type="button"
              className={`filter-tab ${kind === k.id ? "active" : ""}`}
              style={{ flex: "0 0 auto", padding: "5px 11px", fontSize: 11.5 }}
              onClick={() => setKind(k.id)}
            >
              {k.label}
            </button>
          ))}
        </div>

        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", fontSize: 12 }}>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            From <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="message-date-filter" />
          </label>
          <label style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            To <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="message-date-filter" />
          </label>
        </div>

        {error && <p className="form-error" role="alert">{error}</p>}

        {!results && history.length > 0 && (
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <div className="list-label">RECENT SEARCHES</div>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
              {history.map((item) => (
                <button
                  key={item}
                  type="button"
                  className="secondary-button"
                  style={{ fontSize: 12, padding: "4px 10px" }}
                  onClick={() => setQ(item)}
                >
                  <Clock size={12} /> {item}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="pinned-list" style={{ maxHeight: 320 }}>
          {loading && <p className="quiet-empty">Searching…</p>}
          {!loading && results && (
            <>
              {(results.users || []).map((u) => (
                <button key={u.id} type="button" className="pinned-item" onClick={() => { onSelectUser?.(u); onClose(); }} style={{ width: "100%", textAlign: "left", cursor: "pointer" }}>
                  <div className="pinned-item-body">
                    <strong><Users size={13} style={{ display: "inline", marginRight: 5 }} />{u.full_name}</strong>
                    <small>@{u.username}</small>
                  </div>
                </button>
              ))}
              {(results.groups || []).map((g) => (
                <button key={g.id} type="button" className="pinned-item" onClick={() => { onSelectConversation?.(g.id); onClose(); }} style={{ width: "100%", textAlign: "left", cursor: "pointer" }}>
                  <div className="pinned-item-body">
                    <strong><Users size={13} style={{ display: "inline", marginRight: 5 }} />{g.group_name}</strong>
                    <small>Group · {g.member_count} members</small>
                  </div>
                </button>
              ))}
              {(results.messages || []).map((m) => (
                <button key={m.id} type="button" className="pinned-item" onClick={() => { onSelectConversation?.(m.conversation_id, m.id); onClose(); }} style={{ width: "100%", textAlign: "left", cursor: "pointer" }}>
                  <div className="pinned-item-body">
                    <strong>
                      {m.is_pinned ? <Pin size={12} style={{ display: "inline", marginRight: 5 }} /> : kind === "link" ? <Link2 size={12} style={{ display: "inline", marginRight: 5 }} /> : <MessageSquare size={12} style={{ display: "inline", marginRight: 5 }} />}
                      {m.conversation_name}
                    </strong>
                    <p>{m.content}</p>
                    <small>{new Date(m.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</small>
                  </div>
                </button>
              ))}
              {(results.attachments || []).map((a) => {
                const Icon = a.is_voice_message ? Mic : a.mime_type?.startsWith("image/") ? Image : a.mime_type?.startsWith("video/") ? Video : FileText;
                return (
                  <button key={a.id} type="button" className="pinned-item" onClick={() => { onSelectConversation?.(a.conversation_id); onClose(); }} style={{ width: "100%", textAlign: "left", cursor: "pointer" }}>
                    <div className="pinned-item-body">
                      <strong><Icon size={13} style={{ display: "inline", marginRight: 5 }} />{a.original_filename}</strong>
                      <small>{a.mime_type} · {new Date(a.uploaded_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</small>
                    </div>
                  </button>
                );
              })}
              {!(results.users?.length || results.groups?.length || results.messages?.length || results.attachments?.length) && (
                <p className="quiet-empty">No matching results found.</p>
              )}
            </>
          )}
        </div>
      </section>
    </div>
  );
}
