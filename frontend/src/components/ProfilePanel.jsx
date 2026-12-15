import { useEffect, useState } from "react";
import { Download, FileText, Image, Link2, Users, X } from "lucide-react";
import Avatar from "./Avatar";
import api from "../api";

function formatSize(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatIST(value) {
  if (!value) return "";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

async function downloadFile(attachment) {
  const { data } = await api.get(`/attachments/${attachment.id}/download`, { responseType: "blob" });
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = attachment.original_filename;
  link.click();
  URL.revokeObjectURL(url);
}

export default function ProfilePanel({ conversation, person, isOpen, onClose }) {
  const [attachments, setAttachments] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const isGroup = (conversation?.conversation_type || conversation?.type) === "group";
  const members = conversation?.participant_details || [];

  useEffect(() => {
    let active = true;
    if (!isOpen || !conversation?.id) return undefined;
    setLoading(true);
    setError("");
    api.get(`/messages/${conversation.id}/attachments`)
      .then(({ data }) => { if (active) setAttachments(data.items || []); })
      .catch(() => { if (active) setError("Shared files could not be loaded."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [conversation?.id, isOpen]);

  return (
    <>
      <div className={isOpen ? "profile-backdrop visible" : "profile-backdrop"} onClick={onClose} aria-hidden="true" />
      <aside className={isOpen ? "profile-panel open" : "profile-panel"} aria-label="Conversation details">
        <header className="profile-panel-header"><span>Chat details</span><button type="button" onClick={onClose} aria-label="Close chat details"><X size={18} /></button></header>
        <div className="profile-card">
          {isGroup ? <div className="avatar profile-large group-avatar"><Users size={26} /></div> : <Avatar person={person} className="profile-large" />}
          <h2>{isGroup ? conversation.group_name || "Unnamed group" : person?.full_name || "Unavailable user"}</h2>
          {!isGroup && <p>@{person?.username || "unknown"}</p>}
          <span className={person?.status === "online" ? "profile-status online" : "profile-status"}>{isGroup ? `${members.length} members` : person?.status === "online" ? "Online" : "Offline"}</span>
        </div>
        {isGroup && (
          <section className="profile-section">
            <h3>Members <span>{members.length}</span></h3>
            {members.map((member) => <div className="member-row" key={member.id}><Avatar person={member} className="tiny" /><span><b>{member.full_name}</b><small>@{member.username}</small></span></div>)}
            {members.length === 0 && <p className="quiet-empty">Member details unavailable</p>}
          </section>
        )}
        {isGroup && (
          <section className="profile-section about-section">
            <h3>Group information</h3>
            <p>{conversation.description || "A private group conversation."}</p>
            {conversation.created_at && <small>Created {formatIST(conversation.created_at)} IST</small>}
          </section>
        )}
        {!isGroup && (
          <section className="profile-section about-section">
            <h3>About</h3>
            <p>{person?.about || "No status message has been added."}</p>
            {person?.last_seen && person.status !== "online" && <small>Last seen {new Date(person.last_seen).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })} IST</small>}
          </section>
        )}
        <section className="profile-section shared-section">
          <h3>Shared files <span>{attachments.length}</span></h3>
          {loading && <div className="skeleton-list"><i /><i /><i /></div>}
          {error && <p className="attachment-error">{error}</p>}
          {!loading && !error && attachments.map((attachment) => (
            <button type="button" className="shared-file" key={attachment.id} onClick={() => downloadFile(attachment).catch(() => setError("Download failed. Please try again."))}>
              <span className="file-icon">{attachment.mime_type?.startsWith("image/") ? <Image size={18} /> : <FileText size={18} />}</span>
              <span><b>{attachment.original_filename}</b><small>{formatSize(attachment.file_size)}{attachment.uploaded_at ? ` · ${formatIST(attachment.uploaded_at)} IST` : ""}</small></span>
              <Download size={15} />
            </button>
          ))}
          {!loading && !error && attachments.length === 0 && <div className="shared-empty"><Link2 size={17} /><span>No files shared yet</span></div>}
        </section>
      </aside>
    </>
  );
}
