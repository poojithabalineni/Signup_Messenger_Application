import { useEffect, useRef } from "react";
import MessageBubble from "./MessageBubble";

function istDateKey(value) {
  if (!value) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date(value));
  const part = (type) => parts.find((item) => item.type === type)?.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}

export default function MessageList({ messages, loading, query, dateQuery, user, isGroup, participants, onReply, onEdit, onDelete, onCopy, onReact, onRead, onForward, onPin, onSave, onRevokeAttachment, onVotePoll, onClosePoll, onStopLiveLocation }) {
  const bottomRef = useRef(null);
  const visibleMessages = messages.filter((message) => {
    const matchesText = !query || `${message.content || ""} ${message.attachment?.original_filename || ""}`.toLowerCase().includes(query.toLowerCase());
    const matchesDate = !dateQuery || istDateKey(message.created_at) === dateQuery;
    return matchesText && matchesDate;
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [visibleMessages.length]);

  if (loading) {
    return <div className="message-list" aria-label="Loading messages"><div className="message-skeleton theirs" /><div className="message-skeleton mine" /><div className="message-skeleton theirs short" /></div>;
  }
  if ((query || dateQuery) && visibleMessages.length === 0) {
    return <div className="message-empty"><strong>No matching messages</strong><span>Try a different search term or date.</span></div>;
  }
  if (visibleMessages.length === 0) {
    return <div className="message-empty"><div className="empty-icon"><span>✦</span></div><strong>Start a new conversation</strong><span>Send a message to get things going.</span></div>;
  }

  return (
    <div className="message-list" aria-live="polite">
      {visibleMessages.map((message) => (
        <MessageBubble
          key={message.id}
          message={message}
          outgoing={message.sender_id === user.id}
          isGroup={isGroup}
          currentUser={user}
          participants={participants}
          onReply={onReply}
          onEdit={onEdit}
          onDelete={onDelete}
          onCopy={onCopy}
          onReact={onReact}
          onRead={onRead}
          onForward={onForward}
          onPin={onPin}
          onSave={onSave}
          onRevokeAttachment={onRevokeAttachment}
          onVotePoll={onVotePoll}
          onClosePoll={onClosePoll}
          onStopLiveLocation={onStopLiveLocation}
        />
      ))}
      <div ref={bottomRef} />
    </div>
  );
}
