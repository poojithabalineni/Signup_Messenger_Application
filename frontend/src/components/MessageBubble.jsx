import { useEffect, useRef, useState } from "react";
import { AlertCircle, Check, CheckCheck, CheckCircle2, Clock3, Copy, ExternalLink, Forward, Lock, MapPin, MoreHorizontal, Pencil, Pin, PinOff, Radio, Reply, ShieldOff, SmilePlus, Star, Trash2, Vote } from "lucide-react";
import Avatar from "./Avatar";
import AttachmentPreview from "./AttachmentPreview";
import ReactionPicker from "./ReactionPicker";
import VoiceMessagePlayer from "./VoiceMessagePlayer";
import { parseStickerMessage } from "../utils/avatarStickers";

function messageTime(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).format(new Date(value));
}

function formatRemaining(expiresAt) {
  if (!expiresAt) return "";
  const diffSec = Math.max(0, Math.floor((new Date(expiresAt).getTime() - Date.now()) / 1000));
  if (diffSec === 0) return "Expiring…";
  if (diffSec < 60) return `${diffSec}s`;
  if (diffSec < 3600) return `${Math.ceil(diffSec / 60)}m`;
  if (diffSec < 86400) return `${Math.ceil(diffSec / 3600)}h`;
  return `${Math.ceil(diffSec / 86400)}d`;
}

export default function MessageBubble({ message, outgoing, isGroup, currentUser, participants = [], onReply, onEdit, onDelete, onCopy, onReact, onRead, onForward, onPin, onSave, onRevokeAttachment, onVotePoll, onClosePoll, onStopLiveLocation }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [reactionPickerOpen, setReactionPickerOpen] = useState(false);
  const [, setTick] = useState(0);
  const menuRef = useRef(null);
  const rowRef = useRef(null);
  const readSent = useRef(false);
  const deletedForEveryone = message.is_deleted_for_everyone || message.is_deleted;

  useEffect(() => {
    if (!message.expires_at || deletedForEveryone) return undefined;
    const timer = setInterval(() => setTick((t) => t + 1), 30000);
    return () => clearInterval(timer);
  }, [message.expires_at, deletedForEveryone]);

  useEffect(() => {
    readSent.current = false;
    if (outgoing || deletedForEveryone || !onRead || typeof IntersectionObserver === "undefined") return undefined;
    let visible = false;
    const markVisibleAsRead = () => {
      if (visible && !readSent.current && document.visibilityState === "visible") {
        readSent.current = true;
        onRead(message.id);
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      markVisibleAsRead();
    }, { threshold: 0.1 });
    if (rowRef.current) observer.observe(rowRef.current);
    document.addEventListener("visibilitychange", markVisibleAsRead);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", markVisibleAsRead);
    };
  }, [message.id, onRead, outgoing, deletedForEveryone]);

  useEffect(() => {
    const closeOnOutsideClick = (event) => {
      if (menuRef.current && !menuRef.current.contains(event.target)) {
        setMenuOpen(false);
        setReactionPickerOpen(false);
      }
    };
    document.addEventListener("pointerdown", closeOnOutsideClick);
    return () => document.removeEventListener("pointerdown", closeOnOutsideClick);
  }, []);
  const receiptTimes = message.delivery_status === "read"
    ? Object.values(message.read_timestamps || {})
    : Object.values(message.delivered_timestamps || {});
  const latestReceiptTime = receiptTimes.filter(Boolean).sort((left, right) => new Date(left) - new Date(right)).at(-1);
  const receiptTitle = message.delivery_status === "sending"
    ? "Sending"
    : message.delivery_status === "failed"
      ? "Failed to send"
      : message.delivery_status === "read"
        ? `Read${latestReceiptTime ? ` at ${messageTime(latestReceiptTime)} IST` : ""}`
        : message.delivery_status === "delivered"
          ? `Delivered${latestReceiptTime ? ` at ${messageTime(latestReceiptTime)} IST` : ""}`
          : "Sent";
  const statusIcon = message.delivery_status === "sending"
    ? <Clock3 size={13} className="receipt pending" aria-label="Sending" />
    : message.delivery_status === "failed"
      ? <AlertCircle size={13} className="receipt failed" aria-label="Failed to send" />
      : message.delivery_status === "read"
    ? <CheckCheck size={14} className="receipt read" />
    : message.delivery_status === "delivered"
      ? <CheckCheck size={14} className="receipt" />
      : <Check size={14} className="receipt" />;
  const reactions = (message.reactions || []).reduce((groups, reaction) => {
    const group = groups.find((item) => item.emoji === reaction.emoji);
    if (group) group.users.push(reaction.user_id);
    else groups.push({ emoji: reaction.emoji, users: [reaction.user_id] });
    return groups;
  }, []);
  if (message.message_type === "system") {
    return (
      <div className="system-message-row" role="status">
        <span className="system-message-pill">{message.content}</span>
      </div>
    );
  }
  return (
    <article id={`msg-${message.id}`} ref={rowRef} className={`message-row ${outgoing ? "mine" : "theirs"}`}>
      {!outgoing && isGroup && <Avatar person={message.sender} className="sender-avatar" />}
      <div className={`message ${outgoing ? "outgoing" : "incoming"} ${deletedForEveryone ? "deleted-message" : ""}`} onContextMenu={(event) => { event.preventDefault(); if (!deletedForEveryone) setMenuOpen(true); }}>
        {isGroup && <span className="sender-name">{message.sender?.full_name || (outgoing ? currentUser.full_name : "Unavailable user")}</span>}
        {!deletedForEveryone && message.reply_preview && (
          <div className="reply-preview">
            <strong>{message.reply_preview.sender_name || "Message"}</strong>
            <span>{message.reply_preview.content || "Attachment"}</span>
          </div>
        )}
        {deletedForEveryone
          ? <p>This message was deleted.</p>
          : message.message_type === "poll" && message.poll
          ? (() => {
            const totalVotes = message.poll.total_votes || 0;
            return (
              <div className="inline-poll-card">
                <div className="inline-poll-header">
                  <strong className="inline-poll-title">
                    <Vote size={14} className="shrink-0" />
                    <span>{message.poll.title}</span>
                  </strong>
                  <span className={`inline-poll-status ${message.poll.status}`}>{message.poll.status.toUpperCase()}</span>
                </div>
                {message.poll.description && <p className="inline-poll-desc">{message.poll.description}</p>}
                {message.poll.is_anonymous && <small className="inline-poll-note">Anonymous voting</small>}
                <div className="inline-poll-options">
                  {(message.poll.options || []).map((opt) => {
                    const chosen = message.poll.my_votes?.includes(opt.id);
                    const pct = totalVotes > 0 ? Math.round(((opt.vote_count || 0) / totalVotes) * 100) : 0;
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        disabled={message.poll.status !== "open"}
                        className={`inline-poll-option ${chosen ? "selected" : ""}`}
                        onClick={() => onVotePoll?.(message.poll.id, opt.id)}
                      >
                        <span className="inline-poll-option-row">
                          <span className="inline-poll-option-label">{chosen ? "✓ " : ""}{opt.label}</span>
                          <span className="inline-poll-option-stats">{opt.vote_count || 0} ({pct}%)</span>
                        </span>
                        <span className="inline-poll-bar-track">
                          <span className="inline-poll-bar-fill" style={{ width: `${pct}%` }} />
                        </span>
                      </button>
                    );
                  })}
                </div>
                <div className="inline-poll-footer">
                  <small>{totalVotes} vote{totalVotes === 1 ? "" : "s"}</small>
                  {message.poll.status === "open" && message.poll.created_by === currentUser.id && (
                    <button
                      type="button"
                      className="inline-poll-close-btn"
                      onClick={() => onClosePoll?.(message.poll.id)}
                    >
                      Close poll
                    </button>
                  )}
                </div>
                {message.poll.decision_record && (
                  <small className="inline-poll-result">
                    <CheckCircle2 size={12} /> {message.poll.decision_record.summary}
                  </small>
                )}
              </div>
            );
          })()
          : message.message_type === "location" && message.location
          ? (
            <div className="location-card">
              <div className="location-card-header">
                <strong className="location-card-title">
                  {message.location.is_live ? <Radio size={14} style={{ flexShrink: 0, color: message.location.is_active ? "#34d399" : "#94a3b8" }} /> : <MapPin size={14} style={{ flexShrink: 0 }} />}
                  <span>{message.location.label || (message.location.is_live ? "Live location" : "Current location")}</span>
                </strong>
                {message.location.is_live && (
                  <span className={`location-live-badge ${message.location.is_active ? "active" : ""}`}>
                    {message.location.is_active ? "LIVE" : "ENDED"}
                  </span>
                )}
              </div>
              <div className="location-map-wrap">
                <iframe
                  title="Shared location map"
                  className="location-map-frame"
                  src={`https://www.openstreetmap.org/export/embed.html?bbox=${message.location.longitude - 0.006},${message.location.latitude - 0.0045},${message.location.longitude + 0.006},${message.location.latitude + 0.0045}&layer=mapnik&marker=${message.location.latitude},${message.location.longitude}`}
                  loading="lazy"
                />
              </div>
              <div className="location-card-footer">
                <small>
                  Updated {messageTime(message.location.last_updated_at || message.location.created_at)} IST
                </small>
                <a
                  href={`https://www.openstreetmap.org/?mlat=${message.location.latitude}&mlon=${message.location.longitude}#map=16/${message.location.latitude}/${message.location.longitude}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="location-open-link"
                >
                  Open map <ExternalLink size={11} />
                </a>
              </div>
              {outgoing && message.location.is_live && message.location.is_active && (
                <button
                  type="button"
                  className="remove-photo"
                  style={{ padding: "4px 10px", fontSize: 11.5, alignSelf: "flex-start" }}
                  onClick={() => onStopLiveLocation?.(message.location.id)}
                >
                  Stop sharing live location
                </button>
              )}
            </div>
          )
          : message.attachment?.is_revoked
            ? <p className="attachment-error">Attachment access was revoked.</p>
          : (message.message_type === "voice" || message.attachment?.is_voice_message)
          ? <VoiceMessagePlayer attachment={message.attachment} outgoing={outgoing} />
          : message.message_type === "attachment"
          ? <AttachmentPreview attachment={message.attachment} downloadDisabled={!outgoing && message.permissions?.allow_download === false} />
          : (() => {
            const sticker = parseStickerMessage(message.content);
            if (sticker) {
              return (
                <div className="sticker-bubble-content" title={sticker.label} style={{ display: "flex", flexDirection: "column", alignItems: "center", padding: "4px 6px" }}>
                  <img src={sticker.url} alt={`${sticker.label} sticker`} style={{ width: 132, height: 146, objectFit: "contain", display: "block", userSelect: "none" }} />
                </div>
              );
            }
            return <p>{message.content}</p>;
          })()}
        <div className="message-meta">
          {!deletedForEveryone && message.permissions && (!message.permissions.allow_forward || !message.permissions.allow_download || !message.permissions.allow_save) && (
            <small
              className="pinned-badge"
              title="App-level attachment access controls enforced by the backend; screenshots cannot be prevented."
            >
              <Lock size={10} />{" "}
              {!message.permissions.allow_forward && !message.permissions.allow_download && !message.permissions.allow_save
                ? "In-app only"
                : "Custom access"}
            </small>
          )}
          {!deletedForEveryone && message.is_pinned && (
            <small className="pinned-badge" title="Pinned message">
              <Pin size={10} /> Pinned
            </small>
          )}
          {!deletedForEveryone && message.is_saved && (
            <small className="saved-badge" title="Saved message">
              <Star size={10} fill="currentColor" />
            </small>
          )}
          {!deletedForEveryone && message.expires_at && (
            <small className="disappearing-badge" title={`Expires at ${messageTime(message.expires_at)} IST`}>
              ⏳ {formatRemaining(message.expires_at)}
            </small>
          )}
          {!deletedForEveryone && message.is_edited && <small title={`Edited at ${messageTime(message.updated_at)} IST`}>edited · {messageTime(message.updated_at)}</small>}
          <time>{messageTime(message.created_at)}</time>
          {outgoing && !deletedForEveryone && <span className="receipt-wrap" title={receiptTitle} aria-label={receiptTitle}>{statusIcon}</span>}
        </div>
        {!deletedForEveryone && reactions.length > 0 && (
          <div className="message-reactions" aria-label="Message reactions">
            {reactions.map((reaction) => {
              const names = reaction.users.map((id) => id === currentUser.id
                ? "You"
                : participants.find((person) => person.id === id)?.full_name || "Unavailable user");
              return (
                <button
                  type="button"
                  key={reaction.emoji}
                  className={reaction.users.includes(currentUser.id) ? "reaction-chip mine" : "reaction-chip"}
                  title={names.join(", ")}
                  aria-label={`${reaction.emoji}, ${reaction.users.length} reactions: ${names.join(", ")}`}
                  onClick={() => onReact(message, reaction.emoji)}
                >
                  {reaction.emoji}<span>{reaction.users.length}</span>
                </button>
              );
            })}
          </div>
        )}
        {!deletedForEveryone && (
          <div className="message-actions" ref={menuRef}>
            <button type="button" title="Reply" aria-label="Reply to message" onClick={() => onReply(message)}><Reply size={15} /></button>
            <button type="button" title="Add reaction" aria-label="Add reaction" onClick={() => setReactionPickerOpen((open) => !open)}><SmilePlus size={15} /></button>
            <button type="button" title="More actions" aria-label="More message actions" onClick={() => setMenuOpen((open) => !open)}><MoreHorizontal size={16} /></button>
            {reactionPickerOpen && <ReactionPicker onSelect={(emoji) => { onReact(message, emoji); setReactionPickerOpen(false); }} />}
            {menuOpen && (
              <div className="message-menu">
                <button type="button" onClick={() => { onReply(message); setMenuOpen(false); }}><Reply size={14} /> Reply</button>
                <button
                  type="button"
                  disabled={message.permissions?.allow_forward === false}
                  title={message.permissions?.allow_forward === false ? "Forwarding disabled by sender" : "Forward message"}
                  onClick={() => { onForward?.(message); setMenuOpen(false); }}
                >
                  <Forward size={14} /> Forward
                </button>
                {message.content && <button type="button" onClick={() => { onCopy(message); setMenuOpen(false); }}><Copy size={14} /> Copy text</button>}
                <button type="button" onClick={() => { setReactionPickerOpen(true); setMenuOpen(false); }}><SmilePlus size={14} /> React</button>
                <button type="button" onClick={() => { onPin?.(message); setMenuOpen(false); }}>
                  {message.is_pinned ? <><PinOff size={14} /> Unpin</> : <><Pin size={14} /> Pin</>}
                </button>
                <button
                  type="button"
                  disabled={message.permissions?.allow_save === false}
                  title={message.permissions?.allow_save === false ? "Saving disabled by sender" : "Save message"}
                  onClick={() => { onSave?.(message); setMenuOpen(false); }}
                >
                  <Star size={14} fill={message.is_saved ? "currentColor" : "none"} /> {message.is_saved ? "Unsave" : "Save"}
                </button>
                {outgoing && message.attachment?.id && !message.attachment?.is_revoked && (
                  <button type="button" className="danger-action" onClick={() => { onRevokeAttachment?.(message.attachment.id); setMenuOpen(false); }}>
                    <ShieldOff size={14} /> Revoke file access
                  </button>
                )}
                {outgoing && message.message_type === "text" && <button type="button" onClick={() => { onEdit(message); setMenuOpen(false); }}><Pencil size={14} /> Edit</button>}
                <button type="button" className="danger-action" onClick={() => { onDelete(message); setMenuOpen(false); }}><Trash2 size={14} /> Delete</button>
              </div>
            )}
          </div>
        )}
      </div>
    </article>
  );
}
