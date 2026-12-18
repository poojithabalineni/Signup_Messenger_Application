import { useState } from "react";
import { CalendarClock, Pencil, Trash2, X } from "lucide-react";
import ScheduleMessageDialog, { formatScheduledTime } from "./ScheduleMessageDialog";

export default function ScheduledMessagesDialog({
  items = [],
  onClose,
  onUpdate,
  onDelete,
}) {
  const [editingItem, setEditingItem] = useState(null);
  const [busyId, setBusyId] = useState("");
  const [error, setError] = useState("");

  const handleDelete = async (id) => {
    setBusyId(id);
    setError("");
    try {
      await onDelete(id);
    } catch (err) {
      setError(err.response?.data?.detail?.message || "Could not cancel scheduled message.");
    } finally {
      setBusyId("");
    }
  };

  return (
    <>
      <div className="modal-backdrop" role="presentation" onClick={onClose}>
        <section
          className="group-modal scheduled-list-modal"
          role="dialog"
          aria-modal="true"
          aria-labelledby="scheduled-list-title"
          onClick={(e) => e.stopPropagation()}
        >
          <header>
            <div>
              <span className="eyebrow">PENDING QUEUE</span>
              <h2 id="scheduled-list-title">Scheduled messages ({items.length})</h2>
            </div>
            <button type="button" className="icon-button" onClick={onClose} aria-label="Close scheduled messages">
              <X size={18} />
            </button>
          </header>

          {error && <p className="form-error" role="alert">{error}</p>}

          <div className="scheduled-list">
            {items.length === 0 ? (
              <div className="shared-empty">
                <CalendarClock size={18} />
                <span>No pending scheduled messages for this conversation.</span>
              </div>
            ) : (
              items.map((item) => (
                <div key={item.id} className="scheduled-item-card">
                  <div className="scheduled-item-body">
                    <p>{item.content}</p>
                    <small>
                      <CalendarClock size={12} /> {formatScheduledTime(item.scheduled_for, item.timezone_name)} ({item.timezone_name})
                    </small>
                  </div>
                  <div className="scheduled-item-actions">
                    <button
                      type="button"
                      className="icon-button"
                      disabled={busyId === item.id}
                      onClick={() => setEditingItem(item)}
                      title="Edit or reschedule"
                      aria-label="Edit scheduled message"
                    >
                      <Pencil size={15} />
                    </button>
                    <button
                      type="button"
                      className="icon-button danger-action"
                      disabled={busyId === item.id}
                      onClick={() => handleDelete(item.id)}
                      title="Cancel scheduled message"
                      aria-label="Cancel scheduled message"
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      </div>

      {editingItem && (
        <ScheduleMessageDialog
          initialItem={editingItem}
          onClose={() => setEditingItem(null)}
          onConfirm={(payload) => onUpdate(editingItem.id, payload)}
        />
      )}
    </>
  );
}
