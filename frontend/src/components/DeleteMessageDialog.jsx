import { AlertTriangle, Trash2, UserRound, UsersRound, X } from "lucide-react";

export default function DeleteMessageDialog({
  message,
  canDeleteForEveryone,
  busy,
  error,
  onClose,
  onDelete,
}) {
  const preview = message.message_type === "attachment"
    ? message.attachment?.original_filename || "Attachment"
    : message.content;

  return (
    <div className="modal-backdrop" role="presentation" onClick={busy ? undefined : onClose}>
      <section
        className="delete-message-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-message-title"
        onClick={(event) => event.stopPropagation()}
      >
        <header>
          <div className="delete-dialog-icon"><AlertTriangle size={19} /></div>
          <button type="button" className="icon-button" disabled={busy} onClick={onClose} aria-label="Close dialog"><X size={18} /></button>
        </header>
        <h2 id="delete-message-title">Delete message?</h2>
        <p className="delete-message-preview">{preview || "This message"}</p>
        <p className="delete-message-description">Choose whether to remove this message just for you or for everyone in the conversation.</p>
        {error && <p className="form-error" role="alert">{error}</p>}
        <div className="delete-message-options">
          <button type="button" disabled={busy} onClick={() => onDelete("for_me")}>
            <UserRound size={17} />
            <span><strong>Delete for me</strong><small>Others will still see this message.</small></span>
            <Trash2 size={15} />
          </button>
          {canDeleteForEveryone && (
            <button type="button" className="delete-everyone-option" disabled={busy} onClick={() => onDelete("for_everyone")}>
              <UsersRound size={17} />
              <span><strong>Delete for everyone</strong><small>The message will be replaced for all participants.</small></span>
              <Trash2 size={15} />
            </button>
          )}
        </div>
        <footer><button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button></footer>
      </section>
    </div>
  );
}
