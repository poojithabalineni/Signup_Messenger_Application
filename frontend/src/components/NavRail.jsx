import { CircleDashed, HardDrive, LogOut, MessageCircle, MoonStar, Phone, UserPlus, Users } from "lucide-react";
import Avatar from "./Avatar";
import ThemeToggle from "./ThemeToggle";

/**
 * Clean WhatsApp Desktop-inspired slim left navigation rail (Panel 1).
 * Keeps: Chats, Status Updates, Contacts/Groups, Calls, Invite Users,
 * Storage Manager, Dark/Light mode, Sleep mode, Settings, Profile, and Logout.
 * Knowledge Vault and separate Priority Inbox sidebar items are removed.
 */
export default function NavRail({
  user,
  dark,
  sleepMode = false,
  unreadTotal = 0,
  activeSection = "chats",
  onSelectChats,
  onSelectGroups,
  onOpenUpdates,
  onOpenCalls,
  onOpenStorage,
  onOpenInvite,
  onOpenSettings,
  onToggleTheme,
  onToggleSleepMode,
  onLogout,
}) {
  return (
    <nav className="wa-nav-rail" aria-label="Main navigation">
      <div className="wa-rail-group">
        <button
          type="button"
          className={`wa-rail-btn ${activeSection === "chats" ? "active" : ""}`}
          onClick={onSelectChats}
          title="Chats"
          aria-label="Chats"
        >
          <MessageCircle size={20} />
          {unreadTotal > 0 && (
            <span className="wa-rail-badge">{unreadTotal > 99 ? "99+" : unreadTotal}</span>
          )}
        </button>
        <button
          type="button"
          className="wa-rail-btn"
          onClick={onOpenUpdates}
          title="Status"
          aria-label="Status"
        >
          <CircleDashed size={20} />
        </button>
        <button
          type="button"
          className={`wa-rail-btn ${activeSection === "groups" ? "active" : ""}`}
          onClick={onSelectGroups}
          title="Contacts & Groups"
          aria-label="Contacts & Groups"
        >
          <Users size={20} />
        </button>
        <button
          type="button"
          className="wa-rail-btn"
          onClick={onOpenCalls}
          title="Calls"
          aria-label="Calls"
        >
          <Phone size={20} />
        </button>
      </div>

      <div className="wa-rail-group">
        <button
          type="button"
          className="wa-rail-btn"
          onClick={onOpenInvite}
          title="Invite Users"
          aria-label="Invite Users"
        >
          <UserPlus size={19} />
        </button>
        <button
          type="button"
          className="wa-rail-btn"
          onClick={onOpenStorage}
          title="Storage Space"
          aria-label="Storage Space"
        >
          <HardDrive size={19} />
        </button>
        <button
          type="button"
          className={`wa-rail-btn ${sleepMode ? "active" : ""}`}
          onClick={onToggleSleepMode}
          title={sleepMode ? "Sleep mode ON (notifications paused)" : "Sleep mode OFF"}
          aria-label="Toggle Sleep mode"
          aria-pressed={sleepMode}
        >
          <MoonStar size={19} />
        </button>
        <div className="wa-rail-theme-wrap">
          <ThemeToggle dark={dark} onToggle={onToggleTheme} />
        </div>
        <button
          type="button"
          className="wa-rail-avatar-btn"
          onClick={onOpenSettings}
          title="Profile & Settings"
          aria-label="Open Profile & Settings"
        >
          <Avatar person={user} className="tiny" />
        </button>
        <button
          type="button"
          className="wa-rail-btn wa-rail-logout"
          onClick={onLogout}
          title="Logout"
          aria-label="Logout"
        >
          <LogOut size={18} />
        </button>
      </div>
    </nav>
  );
}
