import { useState } from "react";
import { Search, X } from "lucide-react";
import Avatar from "./Avatar";

export default function CreateGroupDialog({ users, onSearch, onClose, onCreate, error }) {
  const [name, setName] = useState("");
  const [selectedIds, setSelectedIds] = useState([]);
  const [submitting, setSubmitting] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    if (name.trim().length < 2) return;
    setSubmitting(true);
    try {
      await onCreate({ group_name: name.trim(), member_ids: selectedIds });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <form className="group-modal" onSubmit={submit} onClick={(event) => event.stopPropagation()}>
        <header><span><b>Create a group</b><small>Bring a few people into one conversation.</small></span><button type="button" onClick={onClose} aria-label="Close dialog"><X size={18} /></button></header>
        {error && <div className="inline-error" role="alert">{error}</div>}
        <label className="field-label">Group name<input value={name} onChange={(event) => setName(event.target.value)} minLength={2} maxLength={100} placeholder="e.g. Design team" required autoFocus /></label>
        <label className="group-search"><Search size={16} /><input onChange={(event) => onSearch(event.target.value)} placeholder="Find people to add" aria-label="Search group members" /></label>
        <div className="group-user-list">
          {users.map((person) => {
            const checked = selectedIds.includes(person.id);
            return (
              <button type="button" key={person.id} className={checked ? "group-user checked" : "group-user"} onClick={() => setSelectedIds((current) => checked ? current.filter((id) => id !== person.id) : [...current, person.id])}>
                <Avatar person={person} className="small" />
                <span><b>{person.full_name}</b><small>@{person.username}</small></span>
                <i className={checked ? "selection-check checked" : "selection-check"}>{checked ? "✓" : ""}</i>
              </button>
            );
          })}
          {users.length === 0 && <p className="quiet-empty">Search for people to add.</p>}
        </div>
        <footer><span>{selectedIds.length} member{selectedIds.length === 1 ? "" : "s"} selected</span><button type="submit" className="primary-button" disabled={submitting}>{submitting ? "Creating…" : "Create group"}</button></footer>
      </form>
    </div>
  );
}
