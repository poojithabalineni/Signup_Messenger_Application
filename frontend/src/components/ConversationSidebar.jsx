import { useMemo, useRef, useState } from "react";
import { Bookmark, MessageCircle, Plus, Search, Settings, Users } from "lucide-react";
import Avatar from "./Avatar";
import LiveClock from "./LiveClock";
import ThemeToggle from "./ThemeToggle";

const filters = ["All", "Unread", "Groups", "Archived"];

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
  return message.content || "Message";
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
  onLogout,
  onSearch,
  onSelect,
  onOpenUser,
  onNewChat,
  onNewGroup,
  onOpenProfileSettings,
  onOpenSavedMessages,
  mobileOpen,
  loading,
}) {
  const [filter, setFilter] = useState("All");
  const searchRef = useRef(null);
  const visible = useMemo(() => conversations.filter((conversation) => {
    const isGroup = (conversation.conversation_type || conversation.type) === "group";
    if (filter === "Unread" && !conversation.unread_count) return false;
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

  return (
    <aside className={mobileOpen ? "sidebar open" : "sidebar"}>
      <header className="sidebar-brand">
        <div className="app-mark"><MessageCircle size={20} fill="currentColor" /></div>
        <div className="brand-copy"><strong>LAN Messenger</strong><small>Private by design</small></div>
        <ThemeToggle dark={dark} onToggle={onThemeToggle} />
      </header>
      <section className="profile-strip">
        <button
          type="button"
          className="profile-strip-trigger"
          onClick={onOpenProfileSettings}
          title="Open My Profile"
          aria-label="Open My Profile"
        >
          <Avatar person={user} />
          <div className="profile-copy">
            <strong>{user.full_name}</strong>
            <span><i className="presence-dot online" />{user.status || "Available"}</span>
          </div>
        </button>
        <button className="logout-button" type="button" onClick={onLogout} aria-label="Sign out" title="Sign out">↗</button>
      </section>
      <LiveClock />
      <div className="sidebar-section-heading">
        <div><span className="eyebrow">YOUR SPACE</span><h2>Messages</h2></div>
        <button className="new-chat-button" type="button" onClick={startNewChat} title="Find people" aria-label="Start a new chat"><Plus size={17} /></button>
      </div>
      <label className="search-field">
        <Search size={16} aria-hidden="true" />
        <input ref={searchRef} value={search} onChange={(event) => onSearch(event.target.value)} placeholder="Search people and chats" aria-label="Search people and conversations" />
        {search && <button type="button" aria-label="Clear search" onClick={() => onSearch("")}>×</button>}
      </label>
      <nav className="conversation-filters" aria-label="Conversation filters">
        {filters.map((item) => <button key={item} type="button" className={filter === item ? "filter-tab active" : "filter-tab"} onClick={() => setFilter(item)}>{item}</button>)}
      </nav>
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
          return (
            <button
              type="button"
              key={conversation.id}
              className={selected?.id === conversation.id ? "conversation-card active" : "conversation-card"}
              onClick={() => onSelect(conversation)}
            >
              <span className="avatar-wrap">
                {person ? <Avatar person={person} /> : <div className="avatar group-avatar"><Users size={18} /></div>}
                <i className={person?.status === "online" ? "presence-dot online" : "presence-dot"} />
              </span>
              <span className="conversation-copy">
                <span className="conversation-title-row"><strong>{titleOf(conversation, user.id)}</strong><time>{lastTime(conversation.last_message_at || conversation.latest_message?.created_at)}</time></span>
                <span className="conversation-preview-row"><small>{isGroup && <b>Group · </b>}{lastMessage(conversation)}</small>{conversation.unread_count > 0 && <b className="unread-count">{conversation.unread_count}</b>}</span>
              </span>
            </button>
          );
        })}
        {loading && <div className="conversation-loading" aria-label="Loading conversations"><i /><i /><i /></div>}
        {!loading && visible.length === 0 && !search && (
          <div className="sidebar-empty-state">
            <div className="empty-icon"><MessageCircle size={20} /></div>
            <strong>{filter === "Archived" ? "No archived chats" : filter === "Unread" ? "All caught up" : filter === "Groups" ? "No group chats yet" : "Your inbox is quiet"}</strong>
            <span>{filter === "All" ? "Search for a person to start a conversation." : "Chats matching this filter will appear here."}</span>
            {filter === "All" && <button type="button" onClick={onNewGroup}><Plus size={15} /> Create a group</button>}
          </div>
        )}
      </div>
      <footer className="sidebar-footer">
        <button type="button" onClick={onOpenProfileSettings}><Settings size={16} /> My Profile</button>
        <button type="button" onClick={onOpenSavedMessages}><Bookmark size={16} /> Saved</button>
        <button type="button" onClick={onNewGroup}><Users size={16} /> Group</button>
      </footer>
    </aside>
  );
}
