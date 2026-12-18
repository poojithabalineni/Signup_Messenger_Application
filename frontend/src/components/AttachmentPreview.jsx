import { useEffect, useState } from "react";
import { Download, FileText } from "lucide-react";
import api from "../api";
import VoiceMessagePlayer from "./VoiceMessagePlayer";

function formatSize(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function AttachmentPreview({ attachment }) {
  const [url, setUrl] = useState("");
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let active = true;
    let objectUrl;
    if (!attachment?.id) return undefined;
    api.get(`/attachments/${attachment.id}/download`, { responseType: "blob" })
      .then(({ data }) => {
        objectUrl = URL.createObjectURL(data);
        if (active) setUrl(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch(() => {
        if (active) setLoadError("Unable to load attachment");
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [attachment?.id]);

  if (!attachment) return <p className="attachment-error">Attachment details unavailable</p>;
  if (attachment.is_voice_message) return <VoiceMessagePlayer attachment={attachment} />;
  if (loadError) return <p className="attachment-error">{loadError}</p>;
  if (!url) return <p className="attachment-loading">Loading {attachment.original_filename || "attachment"}…</p>;
  if (attachment.mime_type?.startsWith("image/")) {
    return <a className="image-attachment" href={url} target="_blank" rel="noreferrer"><img src={url} alt={attachment.original_filename} /><span>{attachment.original_filename}</span></a>;
  }
  if (attachment.mime_type?.startsWith("video/")) {
    return <video className="media-attachment" src={url} controls preload="metadata" />;
  }
  if (attachment.mime_type?.startsWith("audio/")) {
    return <audio className="media-attachment" src={url} controls preload="metadata" />;
  }
  return (
    <a className="file-attachment" href={url} download={attachment.original_filename}>
      <span className="file-icon"><FileText size={22} /></span>
      <span><strong>{attachment.original_filename}</strong><small>{formatSize(attachment.file_size)}</small></span>
      <Download size={16} />
    </a>
  );
}
