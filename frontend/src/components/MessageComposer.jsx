import { useEffect, useRef, useState } from "react";
import { FilePlus2, Send, X } from "lucide-react";
import Avatar from "./Avatar";
import EmojiPicker from "./EmojiPicker";

const supportedFiles = ".jpg,.jpeg,.png,.gif,.webp,.pdf,.doc,.docx,.txt,.xls,.xlsx,.csv,.ppt,.pptx,.zip,.mp4,.mov,.webm,.mp3,.wav,.m4a";

function formatSize(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function MessageComposer({
  draft,
  onDraftChange,
  onSend,
  connection,
  replyTo,
  onClearReply,
  editing,
  onCancelEdit,
  onUpload,
  upload,
}) {
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [pendingFile, setPendingFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const fileRef = useRef(null);
  const textRef = useRef(null);

  useEffect(() => {
    if (!pendingFile || !/^(image|video|audio)\//.test(pendingFile.type)) {
      setPreviewUrl("");
      return undefined;
    }
    const url = URL.createObjectURL(pendingFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [pendingFile]);

  const appendEmoji = (emoji) => {
    const input = textRef.current;
    if (!input) {
      onDraftChange(`${draft}${emoji}`);
      return;
    }
    const start = input.selectionStart ?? draft.length;
    const end = input.selectionEnd ?? draft.length;
    onDraftChange(`${draft.slice(0, start)}${emoji}${draft.slice(end)}`);
    requestAnimationFrame(() => {
      input.focus();
      input.setSelectionRange(start + emoji.length, start + emoji.length);
    });
  };

  const sendFile = async () => {
    if (!pendingFile) return;
    try {
      await onUpload(pendingFile);
      setPendingFile(null);
      if (fileRef.current) fileRef.current.value = "";
    } catch {
      // The parent surfaces the API error in the chat.
    }
  };

  const closeFilePreview = () => {
    if (upload) return;
    setPendingFile(null);
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <>
      {emojiOpen && <div className="emoji-popover"><EmojiPicker onSelect={appendEmoji} onClose={() => setEmojiOpen(false)} /></div>}
      <div className="composer-shell">
        {replyTo && <div className="composer-context"><span><b>Replying to</b><small>{replyTo.sender?.full_name || replyTo.content || "Message"}</small></span><button type="button" onClick={onClearReply} aria-label="Cancel reply"><X size={15} /></button></div>}
        {editing && <div className="composer-context editing-context"><span><b>Editing message</b><small>Update the message and send to save</small></span><button type="button" onClick={onCancelEdit} aria-label="Cancel editing"><X size={15} /></button></div>}
        {upload && <div className="upload-progress"><span>Sending {upload.name}</span><progress max="100" value={upload.progress} /><b>{upload.progress}%</b></div>}
        <form className="composer" onSubmit={onSend}>
          <input ref={fileRef} type="file" accept={supportedFiles} hidden onChange={(event) => setPendingFile(event.target.files?.[0] || null)} />
          <button type="button" className="composer-tool" title="Attach a file" aria-label="Attach a file" onClick={() => fileRef.current?.click()}><FilePlus2 size={19} /></button>
          <button type="button" className="composer-tool emoji-trigger" title="Choose emoji" aria-label="Choose emoji" onClick={() => setEmojiOpen((open) => !open)}>☺</button>
          <textarea
            ref={textRef}
            value={draft}
            onChange={(event) => onDraftChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder="Write a message…"
            rows={1}
            aria-label="Message"
          />
          <span className="composer-hint">↵ send · ⇧↵ new line</span>
          <button className="send-button" type="submit" disabled={!draft.trim() || connection !== "connected"} title={connection === "connected" ? "Send message" : "Waiting for connection"} aria-label="Send message"><Send size={17} /></button>
        </form>
      </div>
      {pendingFile && (
        <div className="modal-backdrop" role="presentation" onClick={closeFilePreview}>
          <section className="file-preview-modal" role="dialog" aria-modal="true" aria-labelledby="file-preview-title" onClick={(event) => event.stopPropagation()}>
            <header><span><b id="file-preview-title">Ready to share</b><small>Confirm the file before sending it to this chat.</small></span><button type="button" disabled={Boolean(upload)} onClick={closeFilePreview} aria-label="Close attachment preview"><X size={18} /></button></header>
            {previewUrl && pendingFile.type.startsWith("image/") && <img className="pending-preview" src={previewUrl} alt={pendingFile.name} />}
            {previewUrl && pendingFile.type.startsWith("video/") && <video className="pending-preview" src={previewUrl} controls />}
            {previewUrl && pendingFile.type.startsWith("audio/") && <audio src={previewUrl} controls />}
            <div className="pending-file"><span className="file-icon"><FilePlus2 size={20} /></span><span><strong>{pendingFile.name}</strong><small>{formatSize(pendingFile.size)}</small></span></div>
            <footer>
              <button type="button" className="secondary-button" disabled={Boolean(upload)} onClick={closeFilePreview}>Remove</button>
              <button type="button" className="send-button" disabled={Boolean(upload)} onClick={sendFile}>{upload ? `Uploading ${upload.progress}%` : "Send attachment"}</button>
            </footer>
          </section>
        </div>
      )}
    </>
  );
}
