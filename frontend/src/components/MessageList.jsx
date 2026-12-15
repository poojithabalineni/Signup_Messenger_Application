import { useEffect, useRef } from "react";
import MessageBubble from "./MessageBubble";

export default function MessageList({ messages, loading, query, user, isGroup, participants, onReply, onEdit, onDelete, onCopy, onReact, onRead }) {
  const bottomRef = useRef(null);
  const visibleMessages = query
    ? messages.filter((message) => `${message.content || ""} ${message.attachment?.original_filename || ""}`.toLowerCase().includes(query.toLowerCase()))
    : messages;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [visibleMessages.length]);

  if (loading) {
    return <div className="message-list" aria-label="Loading messages"><div className="message-skeleton theirs" /><div className="message-skeleton mine" /><div className="message-skeleton theirs short" /></div>;
  }
  if (query && visibleMessages.length === 0) {
    return <div className="message-empty"><strong>No matching messages</strong><span>Try a different search term.</span></div>;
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
        />
      ))}
      <div ref={bottomRef} />
    </div>
  );
}
