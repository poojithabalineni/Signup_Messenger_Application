import { useEffect, useState } from "react";
import { Download, FileText } from "lucide-react";
import api from "../api";
import VoiceMessagePlayer from "./VoiceMessagePlayer";

function formatSize(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function AttachmentPreview({ attachment, downloadDisabled = false }) {
  const [url, setUrl] = useState("");
  const [loadError, setLoadError] = useState("");

  useEffect(() => {
    let active = true;
    let objectUrl;
    if (!attachment?.id || attachment?.is_revoked) return undefined;
    // Use authenticated inline /preview endpoint when device download is disabled so
    // In-app only & View Only attachments can still be viewed inside LAN Messenger.
    const endpoint = downloadDisabled
      ? `/attachments/${attachment.id}/preview`
      : `/attachments/${attachment.id}/download`;
    api.get(endpoint, { responseType: "blob" })
      .then(({ data }) => {
        objectUrl = URL.createObjectURL(data);
        if (active) setUrl(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch((err) => {
        if (active) {
          setLoadError(err?.response?.data?.detail?.message || "Unable to load attachment");
        }
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [attachment?.id, attachment?.is_revoked, downloadDisabled]);

  if (!attachment) return <p className="attachment-error">Attachment details unavailable</p>;
  if (attachment.is_revoked) return <p className="attachment-error">Access to this attachment was revoked by the sender.</p>;
  if (attachment.is_voice_message) return <VoiceMessagePlayer attachment={attachment} />;
  if (loadError) return <p className="attachment-error">{loadError}</p>;
  if (!url) return <p className="attachment-loading">Loading {attachment.original_filename || "attachment"}…</p>;

  if (attachment.mime_type?.startsWith("image/")) {
    return (
      <div className="image-attachment" style={{ cursor: downloadDisabled ? "default" : "pointer", maxWidth: "100%", minWidth: 0, overflow: "hidden" }}>
        <img src={url} alt={attachment.original_filename} style={{ borderRadius: 10, maxWidth: "100%", width: "100%", height: "auto", maxHeight: "50vh", objectFit: "contain", display: "block" }} />
        <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", display: "block", maxWidth: "100%" }}>
          {attachment.original_filename}
          {downloadDisabled ? " · View only" : ""}
        </span>
      </div>
    );
  }
  if (attachment.mime_type === "application/pdf") {
    return (
      <div className="pdf-attachment" style={{ display: "flex", flexDirection: "column", gap: 6, width: "100%", maxWidth: "min(340px, calc(100vw - 96px))", minWidth: 0, overflow: "hidden" }}>
        <iframe
          src={url}
          title={attachment.original_filename}
          style={{ width: "100%", maxWidth: "100%", height: "min(240px, 48vw)", minHeight: 150, borderRadius: 10, border: "1px solid rgba(255,255,255,0.14)", background: "#fff", display: "block" }}
        />
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 8, minWidth: 0 }}>
          <small style={{ opacity: 0.85, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", minWidth: 0, flex: 1 }}>
            {attachment.original_filename} ({formatSize(attachment.file_size)})
          </small>
          <div style={{ display: "flex", gap: 6, flexShrink: 0 }}>
            <a
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              style={{ fontSize: 11, fontWeight: 600, color: "#00a884", textDecoration: "none", padding: "3px 8px", borderRadius: 999, border: "1px solid rgba(0,168,132,0.45)" }}
            >
              Open
            </a>
            {!downloadDisabled && (
              <a
                href={url}
                download={attachment.original_filename}
                aria-label={`Download ${attachment.original_filename}`}
                style={{ display: "inline-flex", alignItems: "center", color: "inherit", opacity: 0.85, padding: 3 }}
              >
                <Download size={14} />
              </a>
            )}
          </div>
        </div>
        {downloadDisabled && (
          <small style={{ opacity: 0.72, fontSize: 10.5 }}>Download disabled by sender</small>
        )}
      </div>
    );
  }
  if (attachment.mime_type?.startsWith("video/")) {
    return (
      <video
        className="media-attachment"
        src={url}
        controls
        controlsList={downloadDisabled ? "nodownload" : undefined}
        preload="metadata"
        style={{ maxWidth: "100%", borderRadius: 10 }}
      />
    );
  }
  if (attachment.mime_type?.startsWith("audio/")) {
    return (
      <audio
        className="media-attachment"
        src={url}
        controls
        controlsList={downloadDisabled ? "nodownload" : undefined}
        preload="metadata"
      />
    );
  }
  if (downloadDisabled) {
    return (
      <div className="file-attachment">
        <span className="file-icon"><FileText size={22} /></span>
        <span>
          <strong>{attachment.original_filename}</strong>
          <small>{formatSize(attachment.file_size)} · Download disabled by sender (preview unavailable for this format)</small>
        </span>
      </div>
    );
  }
  return (
    <a className="file-attachment" href={url} download={attachment.original_filename}>
      <span className="file-icon"><FileText size={22} /></span>
      <span><strong>{attachment.original_filename}</strong><small>{formatSize(attachment.file_size)}</small></span>
      <Download size={16} />
    </a>
  );
}
