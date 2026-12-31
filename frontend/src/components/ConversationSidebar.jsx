import { useMemo, useRef, useState } from "react";
import {
  Archive,
  ArchiveRestore,
  Ban,
  Bell,
  BellOff,
  CircleDashed,
  Eraser,
  Flag,
  Info,
  Lock,
  MessageCircle,
  MessageSquarePlus,
  MoreHorizontal,
  Phone,
  Search,
  Star,
  Trash2,
  User,
  Users,
  X,
} from "lucide-react";
import api from "../api";
import Avatar from "./Avatar";
import ThemeToggle from "./ThemeToggle";
import { formatStickerPreview } from "../utils/avatarStickers";

const filters = ["All", "Unread", "Favourites", "Groups", "Archived"];

function titleOf(conversation, userId) {
  if ((conversation.conversation_type || conversation.type) === "group") return conversation.group_name || "Unnamed group";
  return conversation.other_participant?.full_name
    || conversation.participant_details?.find((person) => person.id !== userId)?.full_name
    || "Unavailable user";
}

function personOf(conversation, userId) {
  if ((conversation.conversation_type || conversation.type) === "group") return null;
  return conversation.other_participant
    || conversation.participant_details?.find((person) => person.id !== userId)
    || null;
}

function lastMessage(conversation) {
  const message = conversation.latest_message;
  if (!message) return "Start a conversation";
  if (message.message_type === "voice") return "Voice message";
  if (message.message_type === "attachment") return message.attachment?.original_filename || "Shared an attachment";
  return formatStickerPreview(message.content) || "Message";
}

function lastTime(value) {
  if (!value) return "";
  const date = new Date(value);
  const now = new Date();
  const dateKey = (valueToFormat) => {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Kolkata",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(valueToFormat);
    const part = (type) => parts.find((item) => item.type === type)?.value;
    return `${part("year")}-${part("month")}-${part("day")}`;
  };
  const dayDifference = (Date.parse(`${dateKey(now)}T00:00:00Z`) - Date.parse(`${dateKey(date)}T00:00:00Z`)) / 86400000;
  if (dayDifference === 0) {
    return new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", hour12: true }).format(date);
  }
  if (dayDifference === 1) return "Yesterday";
  if (dayDifference > 1 && dayDifference < 7) {
    return new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", weekday: "short" }).format(date);
  }
  return new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", day: "numeric", month: "short" }).format(date);
}

export default function ConversationSidebar({
  user,
  conversations,
  users,
  search,
  selected,
  dark,
  onThemeToggle,
  onSearch,
  onSelect,
  onOpenUser,
  onNewChat,
  onNewGroup,
  onOpenProfileSettings,
  onOpenCallHistory,
  onOpenUpdates,
  onConversationsRefresh,
  onOpenContactInfo,
  filter: controlledFilter,
  onFilterChange,
  mobileOpen,
  loading,
}) {
  const [internalFilter, setInternalFilter] = useState("All");
  const filter = controlledFilter || internalFilter;
  const setFilter = onFilterChange || setInternalFilter;
  const searchRef = useRef(null);

  // Swipe / quick action state
  const [swipedId, setSwipedId] = useState(null);
  const [menuConvId, setMenuConvId] = useState(null);
  const [reportConv, setReportConv] = useState(null);
  const [reportReason, setReportReason] = useState("Spam");
  const [reportDetails, setReportDetails] = useState("");
  const [actionBusy, setActionBusy] = useState(false);
  const [actionNote, setActionNote] = useState("");
  const pointerStartX = useRef(null);

  const visible = useMemo(() => conversations.filter((conversation) => {
    const isGroup = (conversation.conversation_type || conversation.type) === "group";
    if (filter === "Unread" && !conversation.unread_count) return false;
    if (filter === "Favourites" && !conversation.is_favourite) return false;
    if (filter === "Groups" && !isGroup) return false;
    if (filter === "Archived" && !conversation.is_archived) return false;
    if (filter !== "Archived" && conversation.is_archived) return false;
    const query = search.trim().toLowerCase();
    return !query || `${titleOf(conversation, user.id)} ${lastMessage(conversation)}`.toLowerCase().includes(query);
  }), [conversations, filter, search, user.id]);

  const startNewChat = () => {
    onNewChat();
    searchRef.current?.focus();
  };

  const refresh = () => {
    onConversationsRefresh?.();
  };

  const runAction = async (fn, successMsg) => {
    setActionBusy(true);
    try {
      await fn();
      setMenuConvId(null);
      setSwipedId(null);
      if (successMsg) {
        setActionNote(successMsg);
        setTimeout(() => setActionNote(""), 2600);
      }
      refresh();
    } catch (err) {
      setActionNote(err?.response?.data?.detail?.message || "Action failed. Please try again.");
      setTimeout(() => setActionNote(""), 3000);
    } finally {
      setActionBusy(false);
    }
  };

  const toggleArchive = (conv) => runAction(
    () => (conv.is_archived ? api.delete(`/conversations/${conv.id}/archive`) : api.put(`/conversations/${conv.id}/archive`)),
    conv.is_archived ? "Chat unarchived" : "Chat archived"
  );

  const toggleMute = (conv) => runAction(
    () => api.put(`/conversations/${conv.id}/mute`, { muted: !conv.is_muted, duration_hours: conv.is_muted ? 0 : 8 }),
    conv.is_muted ? "Chat unmuted" : "Chat muted for 8 hours"
  );

  const toggleFav = (conv) => runAction(
    () => api.put(`/conversations/${conv.id}/favourite`, { is_favourite: !conv.is_favourite }),
    conv.is_favourite ? "Removed from favourites" : "Added to favourites"
  );

  const clearChat = (conv) => {
    if (!window.confirm(`Clear all messages in "${titleOf(conv, user.id)}" for your view only?`)) return;
    runAction(() => api.post(`/conversations/${conv.id}/clear`), "Chat cleared for you");
  };

  const deleteChat = (conv) => {
    if (!window.confirm(`Delete/hide "${titleOf(conv, user.id)}" from your chat list? Other participants will keep their messages.`)) return;
    runAction(() => api.delete(`/conversations/${conv.id}`), "Chat removed from list");
  };

  const toggleBlock = (conv) => {
    const person = personOf(conv, user.id);
    if (!person) return;
    runAction(
      () => (conv.is_blocked_by_me ? api.delete(`/blocks/${person.id}`) : api.post(`/blocks/${person.id}`)),
      conv.is_blocked_by_me ? "Contact unblocked" : "Contact blocked"
    );
  };

  const submitReport = async (e) => {
    e.preventDefault();
    if (!reportConv) return;
    await runAction(
      () => api.post(`/conversations/${reportConv.id}/report`, { reason: reportReason, details: reportDetails.trim() || null }),
      "Report submitted"
    );
    setReportConv(null);
    setReportDetails("");
  };

  const handlePointerDown = (e) => {
    pointerStartX.current = e.clientX;
  };

  const handlePointerUp = (convId, e) => {
    if (pointerStartX.current === null) return;
    const dx = e.clientX - pointerStartX.current;
    pointerStartX.current = null;
    if (dx < -42) setSwipedId(convId);
    else if (dx > 42 && swipedId === convId) setSwipedId(null);
  };

  return (
    <aside className={mobileOpen ? "sidebar open" : "sidebar"}>
      <header className="wa-sidebar-header">
        <div className="wa-sidebar-title">
          <strong>Chats</strong>
        </div>
        <div className="wa-sidebar-header-actions">
          <button type="button" className="icon-button" onClick={startNewChat} title="New chat" aria-label="Start a new chat">
            <MessageSquarePlus size={19} />
          </button>
          <button type="button" className="icon-button" onClick={onNewGroup} title="New group" aria-label="Create a group">
            <Users size={19} />
          </button>
          <span className="mobile-only-theme">
            <ThemeToggle dark={dark} onToggle={onThemeToggle} />
          </span>
        </div>
      </header>
      <label className="search-field">
        <Search size={16} aria-hidden="true" />
        <input ref={searchRef} value={search} onChange={(event) => onSearch(event.target.value)} placeholder="Search or start new chat" aria-label="Search people and conversations" />
        {search && <button type="button" aria-label="Clear search" onClick={() => onSearch("")}>×</button>}
      </label>
      <nav className="conversation-filters" aria-label="Conversation filters">
        {filters.map((item) => <button key={item} type="button" className={filter === item ? "filter-tab active" : "filter-tab"} onClick={() => setFilter(item)}>{item}</button>)}
      </nav>
      {actionNote && (
        <div role="status" style={{ margin: "4px 12px 0", padding: "6px 10px", borderRadius: 8, background: "rgba(0,168,132,0.16)", color: "#00a884", fontSize: 12 }}>
          {actionNote}
        </div>
      )}
      {search && (
        <section className="search-results">
          <div className="list-label">PEOPLE <span>{users.length}</span></div>
          {users.map((person) => (
            <button type="button" className="person-result" key={person.id} onClick={() => onOpenUser(person)}>
              <span className="avatar-wrap"><Avatar person={person} className="small" /><i className={person.status === "online" ? "presence-dot online" : "presence-dot"} /></span>
              <span className="person-result-copy"><strong>{person.full_name}</strong><small>@{person.username}</small></span>
            </button>
          ))}
          {users.length === 0 && <p className="quiet-empty">No people found</p>}
        </section>
      )}
      <div className="conversation-scroll">
        <div className="list-label">{filter === "All" ? "RECENT CHATS" : filter.toUpperCase()} <span>{visible.length}</span></div>
        {visible.map((conversation) => {
          const person = personOf(conversation, user.id);
          const isGroup = (conversation.conversation_type || conversation.type) === "group";
          const isSwiped = swipedId === conversation.id;
          return (
            <div
              key={conversation.id}
              style={{ position: "relative", overflow: "visible" }}
              onPointerDown={handlePointerDown}
              onPointerUp={(e) => handlePointerUp(conversation.id, e)}
            >
              <div style={{ display: "flex", alignItems: "stretch", width: "100%", overflow: "hidden" }}>
                <button
                  type="button"
                  className={selected?.id === conversation.id ? "conversation-card active" : "conversation-card"}
                  onClick={() => {
                    if (isSwiped) { setSwipedId(null); return; }
                    onSelect(conversation);
                  }}
                  style={{ flex: 1, minWidth: 0, transition: "transform 160ms ease" }}
                >
                  <span className="avatar-wrap">
                    {person ? <Avatar person={person} /> : <div className="avatar group-avatar"><Users size={18} /></div>}
                    <i className={person?.status === "online" ? "presence-dot online" : "presence-dot"} />
                  </span>
                  <span className="conversation-copy">
                    <span className="conversation-title-row">
                      <strong style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                        {titleOf(conversation, user.id)}
                        {conversation.is_favourite && <Star size={11} fill="#f59e0b" color="#f59e0b" />}
                        {conversation.is_muted && <BellOff size={11} style={{ opacity: 0.65 }} />}
                      </strong>
                      <time>{lastTime(conversation.last_message_at || conversation.latest_message?.created_at)}</time>
                    </span>
                    <span className="conversation-preview-row">
                      <small>{conversation.is_locked ? <><Lock size={11} style={{ display: "inline", verticalAlign: "-1px", marginRight: 4 }} />Locked chat</> : <>{isGroup && <b>Group · </b>}{lastMessage(conversation)}</>}</small>
                      {conversation.unread_count > 0 && <b className="unread-count">{conversation.unread_count}</b>}
                    </span>
                  </span>
                </button>
                {isSwiped && (
                  <div style={{ display: "flex", alignItems: "stretch", flexShrink: 0 }}>
                    <button
                      type="button"
                      disabled={actionBusy}
                      onClick={() => toggleArchive(conversation)}
                      title={conversation.is_archived ? "Unarchive" : "Archive"}
                      style={{ background: "#005c4b", color: "#fff", border: 0, padding: "0 11px", fontSize: 11, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 2, cursor: "pointer" }}
                    >
                      {conversation.is_archived ? <ArchiveRestore size={14} /> : <Archive size={14} />}
                      <span>{conversation.is_archived ? "Restore" : "Archive"}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setMenuConvId(menuConvId === conversation.id ? null : conversation.id)}
                      title="More actions"
                      style={{ background: "#374248", color: "#fff", border: 0, padding: "0 11px", fontSize: 11, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 2, cursor: "pointer" }}
                    >
                      <MoreHorizontal size={14} />
                      <span>More</span>
                    </button>
                  </div>
                )}
                {!isSwiped && (
                  <button
                    type="button"
                    aria-label="Quick chat actions"
                    title="Swipe left or click for actions"
                    onClick={(e) => { e.stopPropagation(); setSwipedId(conversation.id); setMenuConvId(conversation.id); }}
                    style={{ background: "transparent", border: 0, color: "inherit", opacity: 0.45, padding: "0 6px", cursor: "pointer" }}
                  >
                    <MoreHorizontal size={15} />
                  </button>
                )}
              </div>

              {menuConvId === conversation.id && (
                <div className="message-menu" style={{ top: "100%", right: 8, zIndex: 70, minWidth: 190 }} onClick={(e) => e.stopPropagation()}>
                  <button type="button" onClick={() => toggleMute(conversation)}>
                    {conversation.is_muted ? <><Bell size={14} /> Unmute notifications</> : <><BellOff size={14} /> Mute (8h)</>}
                  </button>
                  <button type="button" onClick={() => { setMenuConvId(null); setSwipedId(null); onSelect(conversation); onOpenContactInfo?.(conversation); }}>
                    <Info size={14} /> Contact info
                  </button>
                  <button type="button" onClick={() => { setMenuConvId(null); setSwipedId(null); onSelect(conversation); onOpenContactInfo?.(conversation); }}>
                    <Lock size={14} /> {conversation.is_locked ? "Manage lock" : "Lock chat"}
                  </button>
                  <button type="button" onClick={() => toggleFav(conversation)}>
                    <Star size={14} fill={conversation.is_favourite ? "#f59e0b" : "none"} /> {conversation.is_favourite ? "Remove favourite" : "Add to favourites"}
                  </button>
                  <button type="button" onClick={() => clearChat(conversation)}>
                    <Eraser size={14} /> Clear chat
                  </button>
                  <button type="button" onClick={() => { setReportConv(conversation); setMenuConvId(null); setSwipedId(null); }}>
                    <Flag size={14} /> Report {isGroup ? "group" : "contact"}
                  </button>
                  {!isGroup && person && (
                    <button type="button" onClick={() => toggleBlock(conversation)}>
                      <Ban size={14} /> {conversation.is_blocked_by_me ? "Unblock contact" : "Block contact"}
                    </button>
                  )}
                  <button type="button" className="danger-action" onClick={() => deleteChat(conversation)}>
                    <Trash2 size={14} /> Delete chat
                  </button>
                </div>
              )}
            </div>
          );
        })}
        {loading && <div className="conversation-loading" aria-label="Loading conversations"><i /><i /><i /></div>}
        {!loading && visible.length === 0 && !search && (
          <div className="sidebar-empty-state">
            <div className="empty-icon"><MessageCircle size={20} /></div>
            <strong>{filter === "Archived" ? "No archived chats" : filter === "Favourites" ? "No favourite chats yet" : filter === "Unread" ? "All caught up" : filter === "Groups" ? "No group chats yet" : "Your inbox is quiet"}</strong>
            <span>{filter === "All" ? "Search for a person to start a conversation." : "Chats matching this filter will appear here."}</span>
            {filter === "All" && <button type="button" onClick={onNewGroup}><Users size={15} /> Create a group</button>}
          </div>
        )}
      </div>
      <nav className="mobile-bottom-nav" aria-label="Mobile navigation">
        <button type="button" className={filter === "All" ? "active" : ""} onClick={() => setFilter("All")}>
          <MessageCircle size={19} />
          <span>Chats</span>
        </button>
        <button type="button" onClick={() => onOpenUpdates?.()}>
          <CircleDashed size={19} />
          <span>Status</span>
        </button>
        <button type="button" onClick={() => onOpenCallHistory?.()}>
          <Phone size={19} />
          <span>Calls</span>
        </button>
        <button type="button" className={filter === "Groups" ? "active" : ""} onClick={() => setFilter("Groups")}>
          <Users size={19} />
          <span>Groups</span>
        </button>
        <button type="button" onClick={() => onOpenProfileSettings?.()}>
          <User size={19} />
          <span>Profile</span>
        </button>
      </nav>

      {reportConv && (
        <div className="modal-backdrop" role="presentation" onClick={() => setReportConv(null)}>
          <section className="group-modal" role="dialog" aria-modal="true" aria-labelledby="report-title" onClick={(e) => e.stopPropagation()}>
            <header>
              <div>
                <span className="eyebrow">REPORT</span>
                <h2 id="report-title">Report {titleOf(reportConv, user.id)}</h2>
              </div>
              <button type="button" className="icon-button" onClick={() => setReportConv(null)} aria-label="Close report dialog"><X size={18} /></button>
            </header>
            <form onSubmit={submitReport} className="edit-profile-form" style={{ borderTop: "none", paddingTop: 0 }}>
              <select value={reportReason} onChange={(e) => setReportReason(e.target.value)}>
                <option value="Spam">Spam</option>
                <option value="Harassment">Harassment</option>
                <option value="Inappropriate content">Inappropriate content</option>
                <option value="Suspicious activity">Suspicious activity</option>
                <option value="Other">Other</option>
              </select>
              <textarea
                rows={3}
                maxLength={500}
                value={reportDetails}
                onChange={(e) => setReportDetails(e.target.value)}
                placeholder="Additional details (optional)…"
              />
              <button type="submit" className="primary-button danger-btn" disabled={actionBusy}>
                <Flag size={14} /> {actionBusy ? "Submitting…" : "Submit report"}
              </button>
            </form>
          </section>
        </div>
      )}
    </aside>
  );
}
