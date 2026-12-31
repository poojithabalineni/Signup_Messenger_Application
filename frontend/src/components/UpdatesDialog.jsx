import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, CircleDashed, Eye, ImagePlus, Pause, Play, Send, Trash2, Type, Video, X } from "lucide-react";
import api from "../api";
import Avatar from "./Avatar";

const BG_SWATCHES = ["#005c4b", "#1e3a8a", "#581c87", "#9a3412", "#0f172a", "#065f46"];
const REACTIONS = ["❤️", "👍", "😂", "🔥", "😮"];
const AUTO_ADVANCE_MS = 6000;

/**
 * WhatsApp-style Status section (no Channels).
 * Supports Text, Photo, and Video statuses with preview, caption, 24h expiration,
 * dedicated full-screen viewer with progress bars, next/prev, pause/resume,
 * reactions, DM replies, view tracking for owner, and delete.
 */
export default function UpdatesDialog({ currentUser, onClose }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [composerMode, setComposerMode] = useState("text"); // text | media
  const [content, setContent] = useState("");
  const [bgColor, setBgColor] = useState(BG_SWATCHES[0]);
  const [mediaFile, setMediaFile] = useState(null);
  const [mediaPreview, setMediaPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Viewer state
  const [viewerIndex, setViewerIndex] = useState(null);
  const [progress, setProgress] = useState(0);
  const [paused, setPaused] = useState(false);
  const [replyText, setReplyText] = useState("");
  const [mediaBlobUrl, setMediaBlobUrl] = useState("");
  const videoRef = useRef(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await api.get("/statuses/");
      setItems(data.items || []);
    } catch {
      setError("Could not load status updates.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!mediaFile) {
      setMediaPreview("");
      return undefined;
    }
    const url = URL.createObjectURL(mediaFile);
    setMediaPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [mediaFile]);

  const activeStatus = viewerIndex !== null ? items[viewerIndex] : null;

  // Fetch authenticated status media blob when viewing image/video status
  useEffect(() => {
    let active = true;
    let objUrl = "";
    setMediaBlobUrl("");
    if (!activeStatus || !activeStatus.media_url) return undefined;
    api.get(activeStatus.media_url.replace(/^\/api/, ""), { responseType: "blob" })
      .then(({ data }) => {
        if (!active) return;
        objUrl = URL.createObjectURL(data);
        setMediaBlobUrl(objUrl);
      })
      .catch(() => {});
    return () => {
      active = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [activeStatus?.id, activeStatus?.media_url]);

  // Mark status as viewed when opened in viewer
  useEffect(() => {
    if (!activeStatus || activeStatus.user_id === currentUser.id) return;
    api.post(`/statuses/${activeStatus.id}/view`).then(() => {
      setItems((curr) => curr.map((it) => (it.id === activeStatus.id ? { ...it, is_viewed: true } : it)));
    }).catch(() => {});
  }, [activeStatus?.id, activeStatus?.user_id, currentUser.id]);

  // Progress bar auto-advance for text/image statuses
  useEffect(() => {
    if (viewerIndex === null || paused || !activeStatus) return undefined;
    if (activeStatus.media_type === "video") return undefined;
    setProgress(0);
    const step = 100 / (AUTO_ADVANCE_MS / 100);
    const timer = setInterval(() => {
      setProgress((p) => {
        if (p + step >= 100) {
          setViewerIndex((idx) => (idx !== null && idx + 1 < items.length ? idx + 1 : null));
          return 0;
        }
        return p + step;
      });
    }, 100);
    return () => clearInterval(timer);
  }, [viewerIndex, paused, activeStatus?.id, activeStatus?.media_type, items.length]);

  const togglePause = () => {
    setPaused((prev) => {
      const next = !prev;
      if (videoRef.current) {
        if (next) videoRef.current.pause();
        else videoRef.current.play().catch(() => {});
      }
      return next;
    });
  };

  const postTextStatus = async (e) => {
    e.preventDefault();
    if (!content.trim()) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api.post("/statuses/", { content: content.trim(), bg_color: bgColor });
      setContent("");
      setNotice("Status published (expires in 24h).");
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not post status.");
    } finally {
      setBusy(false);
    }
  };

  const postMediaStatus = async (e) => {
    e.preventDefault();
    if (!mediaFile) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const form = new FormData();
      form.append("file", mediaFile);
      form.append("caption", content.trim());
      form.append("bg_color", "#0b141a");
      await api.post("/statuses/upload", form, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setMediaFile(null);
      setContent("");
      setComposerMode("text");
      setNotice("Media status published (expires in 24h).");
      await load();
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not upload media status.");
    } finally {
      setBusy(false);
    }
  };

  const react = async (id, emoji) => {
    try {
      const { data } = await api.post(`/statuses/${id}/react`, { emoji });
      setItems((curr) => curr.map((it) => (it.id === id ? { ...it, reactions: data.reactions } : it)));
    } catch { /* ignore */ }
  };

  const sendReply = async (e) => {
    e.preventDefault();
    if (!activeStatus || !replyText.trim()) return;
    try {
      await api.post(`/statuses/${activeStatus.id}/reply`, { text: replyText.trim() });
      setReplyText("");
      setNotice("Reply sent as a direct message.");
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not send reply.");
    }
  };

  const remove = async (id) => {
    try {
      await api.delete(`/statuses/${id}`);
      setItems((curr) => curr.filter((it) => it.id !== id));
      setViewerIndex(null);
    } catch {
      setError("Could not delete status.");
    }
  };

  const myStatuses = items.filter((it) => it.user_id === currentUser.id);
  const otherStatuses = items.filter((it) => it.user_id !== currentUser.id);
  const unviewed = otherStatuses.filter((it) => !it.is_viewed);
  const viewed = otherStatuses.filter((it) => it.is_viewed);

  const openViewerForItem = (item) => {
    const idx = items.findIndex((x) => x.id === item.id);
    if (idx >= 0) {
      setProgress(0);
      setPaused(false);
      setViewerIndex(idx);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="upd-title" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
        <header>
          <div>
            <span className="eyebrow">24-HOUR STATUS</span>
            <h2 id="upd-title"><CircleDashed size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Status</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close status"><X size={18} /></button>
        </header>

        {error && <p className="form-error" role="alert">{error}</p>}
        {notice && <p style={{ fontSize: 12.5, color: "#00a884", margin: 0 }}>{notice}</p>}

        {/* Composer mode tabs */}
        <div style={{ display: "flex", gap: 6 }}>
          <button type="button" className={`filter-tab ${composerMode === "text" ? "active" : ""}`} onClick={() => setComposerMode("text")} style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <Type size={13} /> Text
          </button>
          <button type="button" className={`filter-tab ${composerMode === "media" ? "active" : ""}`} onClick={() => setComposerMode("media")} style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <ImagePlus size={13} /> Photo / Video
          </button>
        </div>

        {composerMode === "text" ? (
          <form onSubmit={postTextStatus} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <textarea
              rows={2}
              maxLength={500}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              placeholder="Write a 24-hour text status…"
              style={{
                padding: "12px 14px",
                borderRadius: 12,
                background: bgColor,
                color: "#ffffff",
                border: "1px solid rgba(255,255,255,0.2)",
                resize: "none",
                textAlign: "center",
                fontWeight: 500,
              }}
            />
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
              <div style={{ display: "flex", gap: 6 }}>
                {BG_SWATCHES.map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setBgColor(c)}
                    aria-label={`Color ${c}`}
                    style={{
                      width: 22,
                      height: 22,
                      borderRadius: "50%",
                      background: c,
                      border: bgColor === c ? "2px solid #ffffff" : "1px solid rgba(255,255,255,0.3)",
                      cursor: "pointer",
                    }}
                  />
                ))}
              </div>
              <button type="submit" className="primary-button" disabled={busy || !content.trim()} style={{ padding: "6px 14px" }}>
                <Send size={14} /> {busy ? "Posting…" : "Post status"}
              </button>
            </div>
          </form>
        ) : (
          <form onSubmit={postMediaStatus} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <label style={{ display: "flex", alignItems: "center", justifyContent: "center", gap: 8, padding: "14px", borderRadius: 12, border: "1.5px dashed rgba(0,168,132,0.5)", cursor: "pointer", fontSize: 13 }}>
              <ImagePlus size={16} color="#00a884" />
              <Video size={16} color="#00a884" />
              <span>{mediaFile ? mediaFile.name : "Choose photo or video (max 50 MB)"}</span>
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp,image/gif,video/mp4,video/webm,video/quicktime"
                hidden
                onChange={(e) => setMediaFile(e.target.files?.[0] || null)}
              />
            </label>
            {mediaPreview && mediaFile?.type.startsWith("image/") && (
              <img src={mediaPreview} alt="Status preview" style={{ maxHeight: 170, borderRadius: 12, objectFit: "contain", background: "#0b141a" }} />
            )}
            {mediaPreview && mediaFile?.type.startsWith("video/") && (
              <video src={mediaPreview} controls style={{ maxHeight: 170, borderRadius: 12, background: "#0b141a" }} />
            )}
            <input value={content} onChange={(e) => setContent(e.target.value)} maxLength={500} placeholder="Add a caption (optional)…" />
            <button type="submit" className="primary-button" disabled={busy || !mediaFile}>
              <Send size={14} /> {busy ? "Uploading…" : "Publish media status"}
            </button>
          </form>
        )}

        <div className="pinned-list" style={{ maxHeight: 280 }}>
          {loading ? <p className="quiet-empty">Loading status updates…</p> : (
            <>
              <div className="list-label">MY STATUS ({myStatuses.length})</div>
              {myStatuses.length === 0 ? (
                <small style={{ opacity: 0.68, padding: "0 4px" }}>No active status posted yet.</small>
              ) : myStatuses.map((s) => (
                <button key={s.id} type="button" className="pinned-item" onClick={() => openViewerForItem(s)} style={{ width: "100%", textAlign: "left", cursor: "pointer" }}>
                  <div style={{ padding: 2, borderRadius: "50%", border: "2.5px solid #00a884" }}>
                    <Avatar person={currentUser} className="tiny" />
                  </div>
                  <div className="pinned-item-body">
                    <strong>{s.media_type === "image" ? "Photo status" : s.media_type === "video" ? "Video status" : s.content.slice(0, 38)}</strong>
                    <small>{new Date(s.created_at).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" })} IST · <Eye size={11} style={{ verticalAlign: "-1px" }} /> {s.view_count || 0} view{s.view_count === 1 ? "" : "s"}</small>
                  </div>
                  <Trash2 size={14} onClick={(e) => { e.stopPropagation(); remove(s.id); }} />
                </button>
              ))}

              {unviewed.length > 0 && (
                <>
                  <div className="list-label" style={{ marginTop: 10 }}>RECENT UPDATES ({unviewed.length})</div>
                  {unviewed.map((s) => (
                    <button key={s.id} type="button" className="pinned-item" onClick={() => openViewerForItem(s)} style={{ width: "100%", textAlign: "left", cursor: "pointer" }}>
                      <div style={{ padding: 2, borderRadius: "50%", border: "2.5px solid #00a884" }}>
                        {s.author && <Avatar person={s.author} className="tiny" />}
                      </div>
                      <div className="pinned-item-body">
                        <strong>{s.author?.full_name || "Contact"}</strong>
                        <small>{s.media_type === "image" ? "Photo" : s.media_type === "video" ? "Video" : s.content.slice(0, 42)}</small>
                      </div>
                    </button>
                  ))}
                </>
              )}

              {viewed.length > 0 && (
                <>
                  <div className="list-label" style={{ marginTop: 10 }}>VIEWED UPDATES ({viewed.length})</div>
                  {viewed.map((s) => (
                    <button key={s.id} type="button" className="pinned-item" onClick={() => openViewerForItem(s)} style={{ width: "100%", textAlign: "left", cursor: "pointer", opacity: 0.78 }}>
                      <div style={{ padding: 2, borderRadius: "50%", border: "2.5px solid #667781" }}>
                        {s.author && <Avatar person={s.author} className="tiny" />}
                      </div>
                      <div className="pinned-item-body">
                        <strong>{s.author?.full_name || "Contact"}</strong>
                        <small>{s.media_type === "image" ? "Photo" : s.media_type === "video" ? "Video" : s.content.slice(0, 42)}</small>
                      </div>
                    </button>
                  ))}
                </>
              )}

              {items.length === 0 && <p className="quiet-empty">No active status updates yet. Share one above!</p>}
            </>
          )}
        </div>
      </section>

      {/* Full-screen Status Viewer */}
      {activeStatus && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Status Viewer"
          onClick={(e) => e.stopPropagation()}
          style={{
            position: "fixed",
            inset: 0,
            zIndex: 120,
            background: activeStatus.media_url ? "#0b141a" : activeStatus.bg_color || "#005c4b",
            color: "#ffffff",
            display: "flex",
            flexDirection: "column",
            padding: 16,
          }}
        >
          {/* Progress segments */}
          <div style={{ display: "flex", gap: 4, maxWidth: 640, width: "100%", margin: "0 auto 12px" }}>
            {items.map((it, idx) => (
              <div key={it.id} style={{ flex: 1, height: 3, borderRadius: 99, background: "rgba(255,255,255,0.28)", overflow: "hidden" }}>
                <div
                  style={{
                    height: "100%",
                    background: "#ffffff",
                    width: idx < viewerIndex ? "100%" : idx === viewerIndex ? `${progress}%` : "0%",
                    transition: "width 100ms linear",
                  }}
                />
              </div>
            ))}
          </div>

          {/* Header */}
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", maxWidth: 640, width: "100%", margin: "0 auto" }}>
            <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
              {activeStatus.author && <Avatar person={activeStatus.author} className="small" />}
              <div>
                <strong style={{ display: "block", fontSize: 14 }}>{activeStatus.author?.full_name || "You"}</strong>
                <small style={{ opacity: 0.8 }}>{new Date(activeStatus.created_at).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" })} IST</small>
              </div>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <button type="button" className="icon-button" style={{ color: "#fff" }} onClick={togglePause} aria-label={paused ? "Resume" : "Pause"}>
                {paused ? <Play size={18} /> : <Pause size={18} />}
              </button>
              {activeStatus.user_id === currentUser.id && (
                <button type="button" className="icon-button" style={{ color: "#fff" }} onClick={() => remove(activeStatus.id)} aria-label="Delete status">
                  <Trash2 size={18} />
                </button>
              )}
              <button type="button" className="icon-button" style={{ color: "#fff" }} onClick={() => setViewerIndex(null)} aria-label="Close viewer">
                <X size={20} />
              </button>
            </div>
          </div>

          {/* Content + nav arrows */}
          <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center", position: "relative", maxWidth: 760, width: "100%", margin: "0 auto", padding: "16px 0" }}>
            <button
              type="button"
              disabled={viewerIndex <= 0}
              onClick={() => { setProgress(0); setViewerIndex((i) => Math.max(0, i - 1)); }}
              aria-label="Previous status"
              style={{ position: "absolute", left: 0, background: "rgba(0,0,0,0.35)", border: 0, color: "#fff", borderRadius: "50%", width: 38, height: 38, display: "flex", alignItems: "center", justifyContent: "center", cursor: "pointer", opacity: viewerIndex <= 0 ? 0.3 : 1 }}
            >
              <ChevronLeft size={20} />
            </button>

            <div style={{ textAlign: "center", maxWidth: 560, width: "100%", padding: "0 48px" }}>
              {activeStatus.media_type === "image" && mediaBlobUrl && (
                <img src={mediaBlobUrl} alt={activeStatus.content || "Status"} style={{ maxHeight: "62vh", maxWidth: "100%", borderRadius: 14, objectFit: "contain" }} />
              )}
              {activeStatus.media_type === "video" && mediaBlobUrl && (
                <video
                  ref={videoRef}
                  src={mediaBlobUrl}
                  autoPlay
                  controls
                  playsInline
                  onTimeUpdate={(e) => {
                    const el = e.currentTarget;
                    if (el.duration) setProgress((el.currentTime / el.duration) * 100);
                  }}
                  onEnded={() => setViewerIndex((idx) => (idx !== null && idx + 1 < items.length ? idx + 1 : null))}
                  style={{ maxHeight: "62vh", maxWidth: "100%", borderRadius: 14 }}
                />
              )}
              {activeStatus.content && (
                <p style={{ fontSize: activeStatus.media_url ? 15 : 24, fontWeight: activeStatus.media_url ? 400 : 600, lineHeight: 1.45, marginTop: activeStatus.media_url ? 12 : 0 }}>
                  {activeStatus.content}
                </p>
              )}
            </div>

            <button
              type="button"
              disabled={viewerIndex >= items.length - 1}
              onClick={() => { setProgress(0); setViewerIndex((i) => Math.min(items.length - 1, i + 1)); }}
              aria-label="Next status"
              style={{ position: "absolute", right: 0, background: "rgba(0,0,0,0.35)", border: 0, color: "#fff", borderRadius: "50%", width: 38, height: 38, display: "flex", alignItems: "center", justifyContent: "center", cursor: "pointer", opacity: viewerIndex >= items.length - 1 ? 0.3 : 1 }}
            >
              <ChevronRight size={20} />
            </button>
          </div>

          {/* Footer: Owner views OR Reply + Reactions */}
          <div style={{ maxWidth: 560, width: "100%", margin: "0 auto", display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", justifyContent: "center", gap: 8 }}>
              {REACTIONS.map((emoji) => (
                <button
                  key={emoji}
                  type="button"
                  onClick={() => react(activeStatus.id, emoji)}
                  style={{ background: "rgba(255,255,255,0.16)", border: 0, borderRadius: 999, padding: "5px 10px", fontSize: 16, cursor: "pointer" }}
                >
                  {emoji}
                </button>
              ))}
            </div>
            {activeStatus.user_id === currentUser.id ? (
              <div style={{ textAlign: "center", fontSize: 13, opacity: 0.9 }}>
                <Eye size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                {activeStatus.view_count || 0} view{activeStatus.view_count === 1 ? "" : "s"}
                {activeStatus.viewers?.length > 0 && (
                  <small style={{ display: "block", opacity: 0.78, marginTop: 4 }}>
                    {activeStatus.viewers.map((v) => v.name || v.username).join(", ")}
                  </small>
                )}
              </div>
            ) : (
              <form onSubmit={sendReply} style={{ display: "flex", gap: 8 }}>
                <input
                  value={replyText}
                  onChange={(e) => setReplyText(e.target.value)}
                  placeholder="Reply to status…"
                  style={{ flex: 1, padding: "9px 14px", borderRadius: 999, border: "1px solid rgba(255,255,255,0.3)", background: "rgba(0,0,0,0.28)", color: "#fff", outline: "none" }}
                />
                <button type="submit" className="primary-button" disabled={!replyText.trim()} style={{ borderRadius: 999, padding: "0 16px" }}>
                  <Send size={15} />
                </button>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
