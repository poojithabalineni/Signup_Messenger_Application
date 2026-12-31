import { useCallback, useEffect, useRef, useState } from "react";
import { Archive, ArchiveRestore, ArrowLeft, CalendarClock, CalendarDays, Inbox, Info, Lock, MessageCircle, MoreVertical, Phone, Pin, Search, Timer, Users, Video, Vote, X } from "lucide-react";
import api from "../api";
import { enqueueOfflineMessage, listOfflineMessages, removeOfflineMessage } from "../services/offlineQueue";
import Avatar from "../components/Avatar";
import ConversationSidebar from "../components/ConversationSidebar";
import NavRail from "../components/NavRail";
import CreateGroupDialog from "../components/CreateGroupDialog";
import DecisionsDialog from "../components/DecisionsDialog";
import DeleteMessageDialog from "../components/DeleteMessageDialog";
import ForwardMessageDialog from "../components/ForwardMessageDialog";
import MessageComposer from "../components/MessageComposer";
import MessageList from "../components/MessageList";
import PinnedMessagesDialog from "../components/PinnedMessagesDialog";
import PriorityInboxDialog from "../components/PriorityInboxDialog";
import ProfilePanel from "../components/ProfilePanel";
import { formatDisappearingLabel } from "../components/DisappearingMessagesDialog";
import ProfileSettingsDialog from "../components/ProfileSettingsDialog";
import SavedMessagesDialog from "../components/SavedMessagesDialog";
import TimelineDialog from "../components/TimelineDialog";
import GlobalSearchDialog from "../components/GlobalSearchDialog";
import UpdatesDialog from "../components/UpdatesDialog";
import StorageManagerDialog from "../components/StorageManagerDialog";
import LocationPickerDialog from "../components/LocationPickerDialog";
import CallsPage from "../components/CallsPage";
import InviteDialog from "../components/InviteDialog";
import { useCall } from "../context/CallContext";
import { useTheme } from "../context/ThemeContext";
import ScheduleMessageDialog from "../components/ScheduleMessageDialog";
import ScheduledMessagesDialog from "../components/ScheduledMessagesDialog";

function personIn(conversation, userId) {
  if ((conversation?.conversation_type || conversation?.type) === "group") return null;
  return conversation?.other_participant
    || conversation?.participant_details?.find((person) => person.id !== userId)
    || null;
}

function conversationName(conversation, userId) {
  if ((conversation?.conversation_type || conversation?.type) === "group") return conversation.group_name || "Unnamed group";
  return personIn(conversation, userId)?.full_name || "Unavailable user";
}

function uniqueMessage(messages, incoming) {
  const pendingIndex = messages.findIndex((message) => message.client_message_id
    && message.client_message_id === incoming?.client_message_id);
  if (pendingIndex !== -1) return messages.map((message, index) => index === pendingIndex ? incoming : message);
  if (!incoming?.id || messages.some((message) => message.id === incoming.id)) return messages;
  return [...messages, incoming];
}

function replaceParticipant(conversation, person) {
  const existingDetails = conversation.participant_details || [];
  const participantDetails = existingDetails.map((member) => member.id === person.id ? person : member);
  if (!existingDetails.some((member) => member.id === person.id) && conversation.other_participant?.id !== person.id) {
    return conversation;
  }
  return {
    ...conversation,
    participant_details: participantDetails,
    other_participant: conversation.other_participant?.id === person.id ? person : conversation.other_participant,
  };
}

function parseError(error, fallback) {
  return error.response?.data?.detail?.message || fallback;
}

export default function Messenger({ user, onLogout, onUserUpdate }) {
  const [conversations, setConversations] = useState([]);
  const [conversationsLoading, setConversationsLoading] = useState(true);
  const [users, setUsers] = useState([]);
  const [search, setSearch] = useState("");
  const [groupSearch, setGroupSearch] = useState("");
  const [selected, setSelected] = useState(null);
  const [messages, setMessages] = useState([]);
  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState(null);
  const [editing, setEditing] = useState(null);
  const [messageSearch, setMessageSearch] = useState("");
  const [dateSearch, setDateSearch] = useState("");
  const [findOpen, setFindOpen] = useState(false);
  const [pinnedOpen, setPinnedOpen] = useState(false);
  const [forwardTarget, setForwardTarget] = useState(null);
  const [savedOpen, setSavedOpen] = useState(false);
  const [sleepMode, setSleepMode] = useState(() => localStorage.getItem("lan_sleep_mode") === "1");
  const [workspaceOpen, setWorkspaceOpen] = useState(false);
  const [decisionsOpen, setDecisionsOpen] = useState(false);
  const [timelineOpen, setTimelineOpen] = useState(false);
  const [unlockedChatIds, setUnlockedChatIds] = useState(() => new Set());
  const [unlockPin, setUnlockPin] = useState("");
  const [unlockError, setUnlockError] = useState("");
  const [unlockBusy, setUnlockBusy] = useState(false);
  const [locationOpen, setLocationOpen] = useState(false);
  const [callHistoryOpen, setCallHistoryOpen] = useState(false);
  const { startCall: startGlobalCall } = useCall() || {};
  const liveWatchRef = useRef(null);
  const [priorityInboxOpen, setPriorityInboxOpen] = useState(false);
  const [globalSearchOpen, setGlobalSearchOpen] = useState(false);
  const [updatesOpen, setUpdatesOpen] = useState(false);
  const [storageOpen, setStorageOpen] = useState(false);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [callsPageOpen, setCallsPageOpen] = useState(false);
  const [headerMenuOpen, setHeaderMenuOpen] = useState(false);
  const [sidebarFilter, setSidebarFilter] = useState("All");
  const [messagePermissions, setMessagePermissions] = useState({ allow_forward: true, allow_download: true, allow_save: true });
  const { dark, toggleTheme } = useTheme();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [groupOpen, setGroupOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [connection, setConnection] = useState("connecting");
  const [typingUser, setTypingUser] = useState("");
  const [messagesLoading, setMessagesLoading] = useState(false);
  const [upload, setUpload] = useState(null);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [groupError, setGroupError] = useState("");
  const [scheduleOpen, setScheduleOpen] = useState(false);
  const [scheduledListOpen, setScheduledListOpen] = useState(false);
  const [scheduledItems, setScheduledItems] = useState([]);
  const socketRef = useRef(null);
  const uploadAbortRef = useRef(null);
  const pendingMessageTimers = useRef(new Map());
  const appliedReadEvents = useRef(new Set());
  const typingTimer = useRef(null);
  const toastTimer = useRef(null);

  const notify = (message) => {
    setToast(message);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(""), 3200);
  };

  const loadConversations = async () => {
    const { data } = await api.get("/conversations/");
    const items = data.items || [];
    setConversations(items);
    if (selected) {
      const current = items.find((item) => item.id === selected.id);
      if (current) setSelected(current);
    }
    return items;
  };

  const applyReadUpdate = useCallback((messageId, readerId, conversationId, readAt) => {
    const key = `${messageId}:${readerId}`;
    if (appliedReadEvents.current.has(key)) return;
    appliedReadEvents.current.add(key);
    setMessages((current) => current.map((message) => message.id === messageId
      ? {
        ...message,
        read_by: [...new Set([...(message.read_by || []), readerId])],
        delivered_to: [...new Set([...(message.delivered_to || []), readerId])],
        read_timestamps: { ...(message.read_timestamps || {}), [readerId]: readAt || message.read_timestamps?.[readerId] },
        delivered_timestamps: { ...(message.delivered_timestamps || {}), [readerId]: readAt || message.delivered_timestamps?.[readerId] },
        delivery_status: "read",
      }
      : message));
    if (readerId === user.id) {
      setConversations((current) => current.map((item) => item.id === (conversationId || selected?.id)
        ? { ...item, unread_count: Math.max(0, (item.unread_count || 0) - 1) }
        : item));
    }
  }, [selected?.id, user.id]);

  const markMessageRead = useCallback(async (messageId) => {
    if (document.visibilityState !== "visible") return;
    try {
      const { data } = await api.post(`/messages/${messageId}/read`);
      if (data.newly_read) applyReadUpdate(messageId, user.id, selected?.id, data.read_at);
    } catch (requestError) {
      setError(parseError(requestError, "Read status could not be synchronized."));
    }
  }, [applyReadUpdate, selected?.id, user.id]);

  useEffect(() => {
    let active = true;
    const finishLoading = () => { if (active) setConversationsLoading(false); };
    api.get("/conversations/")
      .then(({ data }) => { if (active) setConversations(data.items || []); })
      .catch(() => { if (active) setError("Could not load your conversations. Check the backend connection and retry."); })
      .finally(finishLoading);
    return () => { active = false; };
  }, []);

  useEffect(() => {
    localStorage.setItem("lan_theme", dark ? "dark" : "light");
  }, [dark]);

  useEffect(() => () => {
    clearTimeout(toastTimer.current);
    clearTimeout(typingTimer.current);
    pendingMessageTimers.current.forEach((timer) => clearTimeout(timer));
    pendingMessageTimers.current.clear();
  }, []);

  useEffect(() => {
    let active = true;
    const query = groupOpen ? groupSearch : search;
    const timer = setTimeout(() => {
      api.get("/users/", { params: { search: query, limit: 30 } })
        .then(({ data }) => { if (active) setUsers(data.items || []); })
        .catch(() => { if (active) setError("People could not be searched. Please try again."); });
    }, 180);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [search, groupOpen, groupSearch]);

  useEffect(() => {
    const savedPerms = selected?.preferences?.default_message_permissions;
    if (savedPerms) {
      setMessagePermissions({
        allow_forward: savedPerms.allow_forward !== false,
        allow_save: savedPerms.allow_save !== false,
        allow_download: savedPerms.allow_download !== false,
      });
    } else {
      setMessagePermissions({ allow_forward: true, allow_save: true, allow_download: true });
    }
  }, [selected?.id]);

  const updateMessagePermissions = async (nextPerms) => {
    setMessagePermissions(nextPerms);
    if (!selected?.id) return;
    try {
      const { data } = await api.put(`/conversations/${selected.id}/preferences`, {
        default_message_permissions: nextPerms,
      });
      setSelected((curr) => curr && curr.id === selected.id ? { ...curr, preferences: data } : curr);
      setConversations((curr) => curr.map((item) => item.id === selected.id ? { ...item, preferences: data } : item));
    } catch {
      // Keep local selection and surface error
      setError("Could not save message permission defaults.");
    }
  };

  useEffect(() => {
    if (!selected) {
      setMessages([]);
      setConnection("disconnected");
      return undefined;
    }
    let active = true;
    let retryTimer;
    let heartbeatTimer;
    let retryDelay = 900;
    let socket;
    setMessages([]);
    setMessagesLoading(true);
    setError("");

    const connect = async () => {
      try {
        const { data } = await api.get(`/messages/${selected.id}`);
        if (!active) return;
        const history = data.items || [];
        setMessages((current) => {
          const pending = current.filter((message) => ["sending", "failed"].includes(message.delivery_status));
          const stillPending = pending.filter((message) => !history.some((saved) => saved.client_message_id === message.client_message_id));
          pending.filter((message) => !stillPending.includes(message)).forEach((message) => {
            const timer = pendingMessageTimers.current.get(message.client_message_id);
            if (timer) clearTimeout(timer);
            pendingMessageTimers.current.delete(message.client_message_id);
          });
          return [...history, ...stillPending].sort((a, b) => new Date(a.created_at) - new Date(b.created_at));
        });
      } catch {
        if (active) setError("Message history could not be loaded.");
      } finally {
        if (active) setMessagesLoading(false);
      }
      if (!active) return;

      if (document.visibilityState === "visible") {
        api.post(`/messages/${selected.id}/read-all`)
          .then(({ data: readRes }) => {
            if (!active) return;
            if (readRes?.marked_count >= 0) {
              setConversations((current) => current.map((item) => item.id === selected.id ? { ...item, unread_count: 0 } : item));
            }
          })
          .catch(() => {});
      }

      let wsUrl;
      try {
        const { data: ticketRes } = await api.post(`/auth/ws-ticket?conversation_id=${encodeURIComponent(selected.id)}`);
        if (!active) return;
        const protocol = location.protocol === "https:" ? "wss:" : "ws:";
        wsUrl = `${protocol}//${location.host}/ws/chat/${selected.id}?ticket=${encodeURIComponent(ticketRes.ticket)}`;
      } catch {
        if (active) {
          setConnection("reconnecting");
          retryTimer = setTimeout(() => {
            retryDelay = Math.min(retryDelay * 2, 10000);
            connect();
          }, retryDelay);
        }
        return;
      }

      socket = new WebSocket(wsUrl);
      socketRef.current = socket;
      setConnection("connecting");

      socket.onopen = () => {
        retryDelay = 900;
        if (active) setConnection("connected");
        // Sync any offline-queued messages for this conversation idempotently
        listOfflineMessages(selected.id).then(async (queued) => {
          if (!queued.length) return;
          try {
            const { data: syncRes } = await api.post("/messages/sync", {
              messages: queued.map((q) => ({
                client_message_id: q.client_message_id,
                conversation_id: q.conversation_id,
                content: q.content,
                reply_to: q.reply_to || null,
              })),
            });
            for (const item of syncRes.items || []) {
              if (item.status === "synced" && item.message) {
                await removeOfflineMessage(item.client_message_id);
                setMessages((current) => uniqueMessage(current, item.message));
              }
            }
          } catch {
            // Keep queued messages for the next reconnection
          }
        });
        clearInterval(heartbeatTimer);
        heartbeatTimer = setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ event: "ping", data: {} }));
          }
        }, 30000);
      };
      socket.onmessage = (event) => {
        let payload;
        try {
          payload = JSON.parse(event.data);
        } catch {
          setError("Received an invalid real-time update.");
          return;
        }
        const data = payload.data || {};
        if (payload.event === "pong") {
          return;
        }
        if (payload.event === "message.ack" && data.client_message_id) {
          const timer = pendingMessageTimers.current.get(data.client_message_id);
          if (timer) clearTimeout(timer);
          pendingMessageTimers.current.delete(data.client_message_id);
          return;
        }
        if (payload.event === "message.received") {
          setMessages((current) => uniqueMessage(current, data));
          if (data.client_message_id) {
            const timer = pendingMessageTimers.current.get(data.client_message_id);
            if (timer) clearTimeout(timer);
            pendingMessageTimers.current.delete(data.client_message_id);
          }
          setConversations((current) => current.map((item) => item.id === selected.id
            ? {
              ...item,
              latest_message: data,
              last_message_at: data.created_at,
              unread_count: data.sender_id !== user.id && document.visibilityState !== "visible"
                ? (item.unread_count || 0) + 1
                : 0,
            }
            : item));
          if (data.sender_id !== user.id && document.visibilityState === "visible") {
            api.post(`/messages/${data.id}/read`).catch(() => {});
          }
        } else if (payload.event === "message.edited") {
          setMessages((current) => current.map((message) => message.id === data.id ? data : message));
        } else if (payload.event === "message.deleted") {
          setMessages((current) => current.map((message) => message.id === data.message_id
            ? {
              ...message,
              content: null,
              attachment_id: null,
              attachment: null,
              reactions: [],
              reply_preview: null,
              is_deleted: true,
              is_deleted_for_everyone: true,
              deleted_at: data.deleted_at,
              deleted_by: data.deleted_by,
            }
            : message));
          loadConversations().catch(() => setError("Conversation details could not be refreshed."));
        } else if (payload.event === "message.deleted_for_me" && data.user_id === user.id) {
          setMessages((current) => current.filter((message) => message.id !== data.message_id));
          loadConversations().catch(() => setError("Conversation details could not be refreshed."));
        } else if (payload.event === "message.delivered") {
          const delivered = new Set(data.message_ids || []);
          setMessages((current) => current.map((message) => delivered.has(message.id)
            ? {
              ...message,
              delivered_to: [...new Set([...(message.delivered_to || []), data.user_id])],
              delivered_timestamps: { ...(message.delivered_timestamps || {}), [data.user_id]: data.delivered_at },
              delivery_status: message.read_by?.length ? "read" : "delivered",
            }
            : message));
        } else if (payload.event === "message.read") {
          applyReadUpdate(data.message_id, data.user_id, data.conversation_id, data.read_at);
        } else if (payload.event === "message.reaction") {
          setMessages((current) => current.map((message) => message.id === data.message_id
            ? { ...message, reactions: data.reactions }
            : message));
        } else if (payload.event === "message.pinned" || payload.event === "message.unpinned") {
          setMessages((current) => current.map((message) => message.id === data.id
            ? { ...message, is_pinned: data.is_pinned, pinned_at: data.pinned_at, pinned_by: data.pinned_by }
            : message));
        } else if (payload.event === "message.permissions_updated") {
          setMessages((current) => current.map((message) => message.id === data.id
            ? { ...message, permissions: data.permissions, expires_at: data.expires_at }
            : message));
        } else if (payload.event === "attachment.revoked") {
          setMessages((current) => current.map((message) => message.attachment?.id === data.attachment_id
            ? { ...message, attachment: { ...message.attachment, is_revoked: true, download_url: null } }
            : message));
        } else if (payload.event === "proposal.updated" && data.id) {
          setMessages((current) => current.map((message) => message.poll_id === data.id
            ? { ...message, poll: data }
            : message));
        } else if (payload.event === "conversation.theme_updated") {
          setConversations((current) => current.map((item) => item.id === data.conversation_id
            ? { ...item, shared_theme: data.shared_theme }
            : item));
          setSelected((current) => current && current.id === data.conversation_id
            ? { ...current, shared_theme: data.shared_theme }
            : current);
        } else if (payload.event === "location.updated" || payload.event === "location.stopped") {
          setMessages((current) => current.map((message) => message.location?.id === data.id
            ? { ...message, location: data }
            : message));
        } else if (payload.event === "conversation.disappearing_updated") {
          setConversations((current) => current.map((item) => item.id === data.conversation_id
            ? { ...item, disappearing_duration_seconds: data.disappearing_duration_seconds }
            : item));
          setSelected((current) => current && current.id === data.conversation_id
            ? { ...current, disappearing_duration_seconds: data.disappearing_duration_seconds }
            : current);
        } else if (payload.event === "message.expired") {
          const expiredSet = new Set(data.message_ids || []);
          setMessages((current) => current.filter((message) => !expiredSet.has(message.id)));
          loadConversations().catch(() => {});
        } else if (payload.event === "user.blocked") {
          const updateBlock = (item) => {
            if (item.id !== data.conversation_id) return item;
            return {
              ...item,
              is_blocked_by_me: data.blocker_id === user.id ? true : item.is_blocked_by_me,
              has_blocked_me: data.blocked_id === user.id ? true : item.has_blocked_me,
            };
          };
          setConversations((current) => current.map(updateBlock));
          setSelected((current) => current ? updateBlock(current) : current);
        } else if (payload.event === "user.unblocked") {
          const updateUnblock = (item) => {
            if (item.id !== data.conversation_id) return item;
            return {
              ...item,
              is_blocked_by_me: data.blocker_id === user.id ? false : item.is_blocked_by_me,
              has_blocked_me: data.blocked_id === user.id ? false : item.has_blocked_me,
            };
          };
          setConversations((current) => current.map(updateUnblock));
          setSelected((current) => current ? updateUnblock(current) : current);
        } else if (payload.event === "user.profile_updated") {
          const updatedPerson = data.user;
          if (!updatedPerson?.id) return;
          setUsers((current) => current.map((person) => person.id === updatedPerson.id ? updatedPerson : person));
          setConversations((current) => current.map((item) => replaceParticipant(item, updatedPerson)));
          setSelected((current) => current ? replaceParticipant(current, updatedPerson) : current);
          setMessages((current) => current.map((message) => message.sender?.id === updatedPerson.id
            ? { ...message, sender: updatedPerson }
            : message));
          if (updatedPerson.id === user.id) onUserUpdate(updatedPerson);
        } else if (payload.event === "user.online" || payload.event === "user.offline") {
          const status = payload.event === "user.online" ? "online" : "offline";
          setSelected((current) => current?.other_participant?.id === data.user_id
            ? { ...current, other_participant: { ...current.other_participant, status } }
            : current);
          setConversations((current) => current.map((item) => item.id === selected.id && item.other_participant?.id === data.user_id
            ? { ...item, other_participant: { ...item.other_participant, status } }
            : item));
        } else if (payload.event === "typing.start" && data.user_id !== user.id) {
          setTypingUser(personIn(selected, user.id)?.full_name || "Someone");
          clearTimeout(typingTimer.current);
          typingTimer.current = setTimeout(() => setTypingUser(""), 2800);
        } else if (payload.event === "typing.stop") {
          setTypingUser("");
        } else if (payload.event === "error") {
          if (data.client_message_id) {
            const timer = pendingMessageTimers.current.get(data.client_message_id);
            if (timer) clearTimeout(timer);
            pendingMessageTimers.current.delete(data.client_message_id);
            setMessages((current) => current.map((message) => message.client_message_id === data.client_message_id
              ? { ...message, delivery_status: "failed" }
              : message));
          }
          setError(data.message || "The real-time action could not be completed.");
        }
      };
      socket.onclose = () => {
        clearInterval(heartbeatTimer);
        if (!active) return;
        setConnection("reconnecting");
        pendingMessageTimers.current.forEach((timer) => clearTimeout(timer));
        pendingMessageTimers.current.clear();
        setMessages((current) => current.map((message) => message.delivery_status === "sending"
          ? { ...message, delivery_status: "failed" }
          : message));
        retryTimer = setTimeout(() => {
          retryDelay = Math.min(retryDelay * 2, 10000);
          connect();
        }, retryDelay);
      };
      socket.onerror = () => {
        if (active) setConnection("reconnecting");
      };
    };

    connect();
    const reconnectNow = () => {
      if (!active) return;
      if (document.visibilityState === "hidden") return;
      if (!socketRef.current || socketRef.current.readyState === WebSocket.CLOSED || socketRef.current.readyState === WebSocket.CLOSING) {
        clearTimeout(retryTimer);
        retryDelay = 900;
        connect();
      }
    };
    window.addEventListener("online", reconnectNow);
    document.addEventListener("visibilitychange", reconnectNow);
    return () => {
      active = false;
      window.removeEventListener("online", reconnectNow);
      document.removeEventListener("visibilitychange", reconnectNow);
      clearTimeout(retryTimer);
      clearInterval(heartbeatTimer);
      clearTimeout(typingTimer.current);
      socket?.close();
      socketRef.current = null;
    };
  }, [selected?.id, user.id]);

  const openUser = async (contact) => {
    setError("");
    setProfileOpen(false);
    try {
      const { data } = await api.post("/conversations/", { participant_id: contact.id });
      setSelected(data);
      setMobileOpen(false);
      setConversations((current) => [data, ...current.filter((item) => item.id !== data.id)]);
      setSearch("");
    } catch (requestError) {
      setError(parseError(requestError, "Could not open this conversation."));
    }
  };

  const createGroup = async (payload) => {
    setGroupError("");
    try {
      const { data } = await api.post("/groups/", payload);
      const items = await loadConversations();
      setSelected(items.find((item) => item.id === data.id) || {
        ...data,
        conversation_type: "group",
        participant_details: [],
        latest_message: null,
        unread_count: 0,
      });
      setGroupOpen(false);
      setGroupSearch("");
      setMobileOpen(false);
      notify("Group created");
    } catch (requestError) {
      setGroupError(parseError(requestError, "The group could not be created."));
    }
  };

  const changeDraft = (value) => {
    setDraft(value);
    const socket = socketRef.current;
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ event: value ? "typing.start" : "typing.stop", data: {} }));
      clearTimeout(typingTimer.current);
      if (value) {
        typingTimer.current = setTimeout(() => {
          if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ event: "typing.stop", data: {} }));
        }, 1400);
      }
    }
  };

  const sendStickerMessage = async (stickerToken) => {
    if (!selected?.id || !stickerToken) return;
    const socket = socketRef.current;
    const clientMessageId = `${user.id}-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    const optimisticMessage = {
      id: clientMessageId,
      client_message_id: clientMessageId,
      conversation_id: selected.id,
      sender_id: user.id,
      sender: user,
      message_type: "text",
      content: stickerToken,
      read_by: [],
      delivered_to: [user.id],
      reactions: [],
      created_at: new Date().toISOString(),
      delivery_status: "sending",
    };
    setMessages((current) => [...current, optimisticMessage]);
    if (socket && socket.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({
        action: "send_message",
        conversation_id: selected.id,
        content: stickerToken,
        client_message_id: clientMessageId,
        permissions: messagePermissions,
      }));
      return;
    }
    try {
      const { data } = await api.post(`/messages/${selected.id}`, {
        content: stickerToken,
        message_type: "text",
        client_message_id: clientMessageId,
        permissions: messagePermissions,
      });
      setMessages((current) => uniqueMessage(current, data));
    } catch (requestError) {
      setError(parseError(requestError, "Could not send sticker."));
    }
  };

  const sendMessage = async (event) => {
    event.preventDefault();
    const content = draft.trim();
    if (!content || !selected) return;
    if (editing) {
      try {
        const { data } = await api.put(`/messages/${editing.id}`, { content });
        setMessages((current) => current.map((message) => message.id === data.id ? data : message));
        setEditing(null);
        setDraft("");
        notify("Message updated");
      } catch (requestError) {
        setError(parseError(requestError, "The message could not be edited."));
      }
      return;
    }
    const hasRestrictedPerms = !messagePermissions.allow_forward || !messagePermissions.allow_download || !messagePermissions.allow_save;
    if (hasRestrictedPerms) {
      try {
        const { data } = await api.post("/messages/", {
          conversation_id: selected.id,
          message_type: "text",
          content,
          reply_to: replyTo?.id || null,
          permissions: messagePermissions,
        });
        setMessages((current) => uniqueMessage(current, data));
        setDraft("");
        setReplyTo(null);
        setError("");
      } catch (requestError) {
        setError(parseError(requestError, "The message could not be sent."));
      }
      return;
    }
    const socket = socketRef.current;
    const clientMessageId = `${user.id}-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    const optimisticMessage = {
      id: clientMessageId,
      client_message_id: clientMessageId,
      conversation_id: selected.id,
      sender_id: user.id,
      sender: user,
      message_type: "text",
      content,
      reply_to: replyTo?.id || null,
      reply_preview: replyTo ? {
        sender_name: replyTo.sender?.full_name || user.full_name,
        content: replyTo.content || "Attachment",
      } : null,
      read_by: [],
      delivered_to: [user.id],
      reactions: [],
      created_at: new Date().toISOString(),
      delivery_status: (!socket || socket.readyState !== WebSocket.OPEN) ? "queued" : "sending",
    };
    setMessages((current) => [...current, optimisticMessage]);
    if (!socket || socket.readyState !== WebSocket.OPEN) {
      await enqueueOfflineMessage({
        client_message_id: clientMessageId,
        conversation_id: selected.id,
        content,
        reply_to: replyTo?.id || null,
      });
      setDraft("");
      setReplyTo(null);
      notify("Offline — message queued for sync");
      return;
    }
    try {
      socket.send(JSON.stringify({
        event: "message.send",
        data: { content, reply_to: replyTo?.id || null, client_message_id: clientMessageId },
      }));
      const timer = setTimeout(() => {
        pendingMessageTimers.current.delete(clientMessageId);
        setMessages((current) => current.map((message) => message.client_message_id === clientMessageId
          ? { ...message, delivery_status: "failed" }
          : message));
      }, 12000);
      pendingMessageTimers.current.set(clientMessageId, timer);
    } catch (sendError) {
      setMessages((current) => current.map((message) => message.client_message_id === clientMessageId
        ? { ...message, delivery_status: "failed" }
        : message));
      setError("The message could not be sent. Check your connection and retry.");
      return;
    }
    setDraft("");
    setReplyTo(null);
    setError("");
    socket.send(JSON.stringify({ event: "typing.stop", data: {} }));
  };

  const sendVoiceMessage = async (blob, durationSeconds, filename) => {
    if (!selected) return;
    const form = new FormData();
    form.append("conversation_id", selected.id);
    form.append("duration_seconds", String(Math.round(durationSeconds * 100) / 100));
    form.append("allow_forward", String(messagePermissions.allow_forward));
    form.append("allow_save", String(messagePermissions.allow_save));
    form.append("allow_download", String(messagePermissions.allow_download));
    form.append("file", blob, filename || "voice-message.webm");
    const controller = new AbortController();
    uploadAbortRef.current = controller;
    setUpload({ name: "Voice message", progress: 0 });
    setError("");
    try {
      const { data } = await api.post("/attachments/voice", form, {
        signal: controller.signal,
        onUploadProgress: (progress) => setUpload((current) => current && ({
          ...current,
          progress: progress.total ? Math.round((progress.loaded * 100) / progress.total) : 0,
        })),
      });
      if (data?.message) {
        setMessages((current) => uniqueMessage(current, data.message));
      }
      notify("Voice message sent");
      loadConversations().catch(() => {});
    } catch (requestError) {
      if (requestError?.name === "CanceledError") {
        notify("Upload cancelled");
      } else {
        setError(parseError(requestError, "Voice message upload failed."));
      }
      throw requestError;
    } finally {
      uploadAbortRef.current = null;
      setUpload(null);
    }
  };

  const uploadFile = async (file) => {
    if (!selected) return;
    const form = new FormData();
    form.append("conversation_id", selected.id);
    form.append("allow_forward", String(messagePermissions.allow_forward));
    form.append("allow_save", String(messagePermissions.allow_save));
    form.append("allow_download", String(messagePermissions.allow_download));
    form.append("file", file);
    const controller = new AbortController();
    uploadAbortRef.current = controller;
    setUpload({ name: file.name, progress: 0 });
    setError("");
    try {
      const { data } = await api.post("/attachments/upload", form, {
        signal: controller.signal,
        onUploadProgress: (progress) => setUpload((current) => current && ({
          ...current,
          progress: progress.total ? Math.round((progress.loaded * 100) / progress.total) : 0,
        })),
      });
      if (data?.message) {
        setMessages((current) => uniqueMessage(current, data.message));
      }
      notify("Attachment sent");
      loadConversations().catch(() => {});
    } catch (requestError) {
      if (requestError?.name === "CanceledError") {
        notify("Upload cancelled");
      } else {
        setError(parseError(requestError, "Attachment upload failed."));
      }
      throw requestError;
    } finally {
      uploadAbortRef.current = null;
      setUpload(null);
    }
  };

  const cancelUpload = () => {
    uploadAbortRef.current?.abort();
  };

  const editMessage = (message) => {
    setEditing(message);
    setReplyTo(null);
    setDraft(message.content || "");
  };

  const deleteMessage = (message) => {
    setDeleteTarget(message);
    setDeleteError("");
  };

  const confirmDeleteMessage = async (deleteType) => {
    if (!deleteTarget) return;
    setDeleteBusy(true);
    setDeleteError("");
    try {
      const { data } = await api.delete(`/messages/${deleteTarget.id}`, {
        data: { delete_type: deleteType },
      });
      if (deleteType === "for_me") {
        setMessages((current) => current.filter((message) => message.id !== deleteTarget.id));
      } else {
        setMessages((current) => current.map((message) => message.id === deleteTarget.id
          ? {
            ...message,
            content: null,
            attachment_id: null,
            attachment: null,
            reactions: [],
            reply_preview: null,
            is_deleted: true,
            is_deleted_for_everyone: true,
            deleted_at: data.deleted_at,
            deleted_by: data.deleted_by,
          }
          : message));
      }
      setDeleteTarget(null);
      notify(deleteType === "for_me" ? "Message deleted for you" : "Message deleted for everyone");
      loadConversations().catch(() => setError("Conversation details could not be refreshed."));
    } catch (requestError) {
      setDeleteError(parseError(requestError, "Message could not be deleted."));
    } finally {
      setDeleteBusy(false);
    }
  };

  const copyMessage = async (message) => {
    if (!message.content) return;
    try {
      await navigator.clipboard.writeText(message.content);
      notify("Message copied");
    } catch {
      setError("Clipboard access is unavailable in this browser.");
    }
  };

  const reactToMessage = async (message, emoji) => {
    const currentReaction = message.reactions?.find((reaction) => reaction.user_id === user.id);
    try {
      const { data } = currentReaction?.emoji === emoji
        ? await api.delete(`/messages/${message.id}/reactions`)
        : await api.put(`/messages/${message.id}/reactions`, { emoji });
      setMessages((current) => current.map((item) => item.id === message.id
        ? { ...item, reactions: data.reactions }
        : item));
    } catch (requestError) {
      setError(parseError(requestError, "Your reaction could not be saved."));
    }
  };

  const togglePinMessage = async (message) => {
    try {
      const { data } = message.is_pinned
        ? await api.delete(`/messages/${message.id}/pin`)
        : await api.post(`/messages/${message.id}/pin`);
      setMessages((current) => current.map((item) => item.id === message.id ? { ...item, ...data } : item));
      notify(data.is_pinned ? "Message pinned" : "Message unpinned");
    } catch (requestError) {
      setError(parseError(requestError, "Could not update pinned status."));
    }
  };

  const toggleSaveMessage = async (message) => {
    try {
      const { data } = message.is_saved
        ? await api.delete(`/messages/${message.id}/save`)
        : await api.post(`/messages/${message.id}/save`);
      setMessages((current) => current.map((item) => item.id === message.id ? { ...item, is_saved: data.is_saved } : item));
      notify(data.is_saved ? "Message saved" : "Removed from saved messages");
    } catch (requestError) {
      setError(parseError(requestError, "Could not update saved status."));
    }
  };

  const forwardMessage = async (messageId, targetConversationId) => {
    await api.post(`/messages/${messageId}/forward`, { target_conversation_id: targetConversationId });
    notify("Message forwarded");
    loadConversations().catch(() => {});
  };

  const revokeAttachment = async (attachmentId) => {
    try {
      await api.post(`/attachments/${attachmentId}/revoke`);
      setMessages((current) => current.map((m) => m.attachment?.id === attachmentId
        ? { ...m, attachment: { ...m.attachment, is_revoked: true, download_url: null } }
        : m));
      notify("Attachment access revoked");
    } catch (requestError) {
      setError(parseError(requestError, "Could not revoke attachment access."));
    }
  };

  const votePoll = async (proposalId, optionId) => {
    try {
      const { data } = await api.post(`/proposals/${proposalId}/votes`, { option_ids: [optionId] });
      setMessages((current) => current.map((m) => m.poll_id === data.id ? { ...m, poll: data } : m));
    } catch (requestError) {
      setError(parseError(requestError, "Could not record vote."));
    }
  };

  const closePoll = async (proposalId) => {
    try {
      const { data } = await api.post(`/proposals/${proposalId}/close`);
      setMessages((current) => current.map((m) => m.poll_id === data.id ? { ...m, poll: data } : m));
      notify("Poll closed");
    } catch (requestError) {
      setError(parseError(requestError, "Could not close poll."));
    }
  };

  const jumpToMessage = (messageId) => {
    const el = document.getElementById(`msg-${messageId}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("message-highlight");
      setTimeout(() => el.classList.remove("message-highlight"), 1600);
    }
  };

  const jumpToSavedConversation = (conversationId, messageId) => {
    const target = conversations.find((c) => c.id === conversationId);
    if (target) {
      setSelected(target);
      setMobileOpen(false);
      setTimeout(() => jumpToMessage(messageId), 450);
    }
  };

  const loadScheduledMessages = useCallback(async (conversationId) => {
    if (!conversationId) {
      setScheduledItems([]);
      return;
    }
    try {
      const { data } = await api.get("/scheduled-messages/", { params: { conversation_id: conversationId, status: "pending" } });
      setScheduledItems(data.items || []);
    } catch {
      // Keep UI responsive
    }
  }, []);

  useEffect(() => {
    loadScheduledMessages(selected?.id);
  }, [selected?.id, loadScheduledMessages]);

  const scheduleMessage = async ({ content, scheduled_for, timezone_name }) => {
    if (!selected) return;
    await api.post("/scheduled-messages/", {
      conversation_id: selected.id,
      content,
      scheduled_for,
      timezone_name,
      reply_to: replyTo?.id || null,
    });
    setDraft("");
    setReplyTo(null);
    await loadScheduledMessages(selected.id);
    notify("Message scheduled");
  };

  const updateScheduledMessage = async (id, payload) => {
    await api.put(`/scheduled-messages/${id}`, payload);
    await loadScheduledMessages(selected?.id);
    notify("Scheduled message updated");
  };

  const deleteScheduledMessage = async (id) => {
    await api.delete(`/scheduled-messages/${id}`);
    await loadScheduledMessages(selected?.id);
    notify("Scheduled message cancelled");
  };

  const toggleArchiveConversation = async () => {
    if (!selected) return;
    const shouldRestore = Boolean(selected.is_archived);
    try {
      await api.request({
        method: shouldRestore ? "delete" : "put",
        url: `/conversations/${selected.id}/archive`,
      });
      setConversations((current) => current.map((item) => item.id === selected.id ? { ...item, is_archived: !shouldRestore } : item));
      setSelected((current) => current ? { ...current, is_archived: !shouldRestore } : current);
      notify(shouldRestore ? "Conversation restored" : "Conversation archived");
    } catch (requestError) {
      setError(parseError(requestError, shouldRestore ? "Conversation could not be restored." : "Conversation could not be archived."));
    }
  };

  const activePerson = personIn(selected, user.id);
  const isGroup = (selected?.conversation_type || selected?.type) === "group";
  const isMobileClass = mobileOpen ? "mobile-sidebar-open" : selected ? "has-chat" : "";
  const pinnedMessages = messages.filter((m) => m.is_pinned && !m.is_deleted_for_everyone && !m.is_deleted);
  const latestPinned = pinnedMessages[pinnedMessages.length - 1] || null;
  const chatPrefs = selected?.preferences || {};
  const sharedTheme = selected?.shared_theme || {};
  const activeWallpaper = sharedTheme.wallpaper || chatPrefs.wallpaper || "default";
  const activeBubble = sharedTheme.bubble_style || chatPrefs.bubble_style || "rounded";
  const activeBg = sharedTheme.background_color || chatPrefs.background_color || "";
  const activeFont = sharedTheme.font_family === "aurora" ? "'Space Grotesk', 'Inter', system-ui, sans-serif"
    : sharedTheme.font_family === "serif" ? "Georgia, Cambria, serif"
      : sharedTheme.font_family === "mono" ? "ui-monospace, SFMono-Regular, monospace"
        : sharedTheme.font_family === "rounded" ? "'Nunito', 'SF Pro Rounded', system-ui, sans-serif"
          : undefined;
  const chatPanelClass = `chat-panel wallpaper-${activeWallpaper} bubble-${activeBubble} font-${chatPrefs.font_size || "medium"}`;
  const chatPanelStyle = {
    ...(activeBg ? { backgroundColor: activeBg } : {}),
    ...(activeFont ? { fontFamily: activeFont } : {}),
    ...(sharedTheme.accent_color ? { "--accent": sharedTheme.accent_color } : {}),
  };

  const sendLocation = async (payload) => {
    if (!selected) return;
    setLocationOpen(false);
    try {
      const { data } = await api.post(`/conversations/${selected.id}/location`, payload);
      setMessages((curr) => (curr.some((m) => m.id === data.id) ? curr : [...curr, data]));
      notify(payload.is_live ? "Live location sharing started" : "Location shared");
      if (payload.is_live && data.location?.id && navigator.geolocation) {
        let lastSent = Date.now();
        if (liveWatchRef.current) navigator.geolocation.clearWatch(liveWatchRef.current);
        liveWatchRef.current = navigator.geolocation.watchPosition(
          (pos) => {
            if (Date.now() - lastSent < 15000) return;
            lastSent = Date.now();
            api.patch(`/locations/${data.location.id}`, {
              latitude: pos.coords.latitude,
              longitude: pos.coords.longitude,
              accuracy: pos.coords.accuracy,
            }).catch(() => {});
          },
          () => {},
          { enableHighAccuracy: true, maximumAge: 10000 }
        );
      }
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not share location.");
    }
  };

  const stopLiveLocation = async (locationId) => {
    if (liveWatchRef.current && navigator.geolocation) {
      navigator.geolocation.clearWatch(liveWatchRef.current);
      liveWatchRef.current = null;
    }
    try {
      await api.post(`/locations/${locationId}/stop`);
      notify("Live location sharing stopped");
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not stop live location.");
    }
  };

  const startCall = async (callType) => {
    if (!selected || !startGlobalCall) return;
    try {
      await startGlobalCall(selected.id, callType);
    } catch (err) {
      setError(err?.response?.data?.detail?.message || "Could not start call.");
    }
  };

  // Restore saved draft when switching conversations & handle Cmd/Ctrl+K shortcut
  useEffect(() => {
    if (!selected?.id) return;
    try {
      const savedDraft = localStorage.getItem(`lan_draft:${selected.id}`) || "";
      setDraft(savedDraft);
    } catch {
      /* ignore storage errors */
    }
  }, [selected?.id]);

  useEffect(() => {
    if (!selected?.id || editing) return;
    try {
      if (draft) localStorage.setItem(`lan_draft:${selected.id}`, draft);
      else localStorage.removeItem(`lan_draft:${selected.id}`);
    } catch {
      /* ignore storage errors */
    }
  }, [draft, selected?.id, editing]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setGlobalSearchOpen(true);
      } else if (e.key === "Escape") {
        setFindOpen(false);
        setGlobalSearchOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const totalUnread = conversations.reduce(
    (sum, item) => sum + (item.is_archived ? 0 : Number(item.unread_count || 0)),
    0
  );

  return (
    <main className={`messenger wa-three-panel ${dark ? "dark" : "light"} ${profileOpen ? "has-profile" : ""} ${isMobileClass}`}>
      <NavRail
        user={user}
        dark={dark}
        sleepMode={sleepMode}
        unreadTotal={totalUnread}
        activeSection={sidebarFilter === "Groups" ? "groups" : "chats"}
        onSelectChats={() => { setCallsPageOpen(false); setSidebarFilter("All"); setMobileOpen(true); }}
        onSelectGroups={() => { setCallsPageOpen(false); setSidebarFilter("Groups"); setMobileOpen(true); }}
        onOpenUpdates={() => setUpdatesOpen(true)}
        onOpenCalls={() => { setCallsPageOpen(true); setMobileOpen(false); }}
        onOpenStorage={() => setStorageOpen(true)}
        onOpenInvite={() => setInviteOpen(true)}
        onOpenSettings={() => setSettingsOpen(true)}
        onToggleTheme={toggleTheme}
        onToggleSleepMode={() => {
          setSleepMode((prev) => {
            const next = !prev;
            localStorage.setItem("lan_sleep_mode", next ? "1" : "0");
            return next;
          });
        }}
        onLogout={onLogout}
      />
      <ConversationSidebar
        user={user}
        conversations={conversations}
        users={users}
        search={search}
        selected={selected}
        dark={dark}
        onThemeToggle={toggleTheme}
        onLogout={onLogout}
        onSearch={setSearch}
        onSelect={(conversation) => { setSelected(conversation); setMobileOpen(false); setProfileOpen(false); }}
        onOpenUser={openUser}
        onNewChat={() => setSearch("")}
        onNewGroup={() => { setGroupError(""); setGroupOpen(true); }}
        onOpenProfileSettings={() => setSettingsOpen(true)}
        onOpenSavedMessages={() => setSavedOpen(true)}
        onOpenCallHistory={() => { setCallsPageOpen(true); setMobileOpen(false); }}
        onOpenUpdates={() => setUpdatesOpen(true)}
        onOpenStorage={() => setStorageOpen(true)}
        onConversationsRefresh={() => loadConversations()}
        onOpenContactInfo={() => setProfileOpen(true)}
        filter={sidebarFilter}
        onFilterChange={setSidebarFilter}
        mobileOpen={mobileOpen}
        loading={conversationsLoading}
      />

      {callsPageOpen ? (
        <CallsPage
          currentUser={user}
          onBack={() => setCallsPageOpen(false)}
          onCallBack={async (convId, callType) => {
            const target = conversations.find((c) => c.id === convId);
            if (target) setSelected(target);
            setCallsPageOpen(false);
            try {
              await startGlobalCall?.(convId, callType);
            } catch (err) {
              setError(err?.response?.data?.detail?.message || "Could not start call.");
            }
          }}
        />
      ) : (
      <section className={chatPanelClass} style={chatPanelStyle}>
        {selected ? (
          <>
            <header className="chat-header">
              <button type="button" className="mobile-back icon-button" onClick={() => setMobileOpen(true)} title="Back to conversations" aria-label="Back to conversations"><ArrowLeft size={18} /></button>
              {activePerson ? <Avatar person={activePerson} className="header-avatar" /> : <div className="avatar header-avatar group-avatar"><Users size={19} /></div>}
              <div className="chat-contact">
                <div className="chat-contact-title-row">
                  <strong>{conversationName(selected, user.id)}</strong>
                  {selected.disappearing_duration_seconds > 0 && (
                    <span className="header-disappearing-pill" title={`Disappearing messages ON (${formatDisappearingLabel(selected.disappearing_duration_seconds)})`}>
                      <Timer size={12} /> {formatDisappearingLabel(selected.disappearing_duration_seconds)}
                    </span>
                  )}
                </div>
                <span className={activePerson?.status === "online" ? "presence-text online" : "presence-text"}>
                  {connection === "reconnecting" ? "Reconnecting…" : isGroup ? `${selected.participant_details?.length || selected.participants?.length || 0} members` : activePerson?.status === "online" ? "Online" : activePerson?.last_seen ? `Last seen ${new Date(activePerson.last_seen).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit" })} IST` : "Offline"}
                </span>
              </div>
              {findOpen && (
                <div className="message-search-group">
                  <label className="message-search"><Search size={15} /><input value={messageSearch} onChange={(event) => setMessageSearch(event.target.value)} placeholder="Find in this chat" autoFocus /></label>
                  <input type="date" className="message-date-filter" value={dateSearch} onChange={(e) => setDateSearch(e.target.value)} aria-label="Filter messages by date" />
                  <button type="button" className="icon-button" onClick={() => { setFindOpen(false); setMessageSearch(""); setDateSearch(""); }} aria-label="Close search"><X size={15} /></button>
                </div>
              )}
              <div className="chat-header-actions" style={{ position: "relative" }}>
                <button
                  type="button"
                  className="icon-button"
                  title={isGroup ? "Group voice call" : "Voice call"}
                  aria-label={isGroup ? "Group voice call" : "Voice call"}
                  onClick={() => startCall("voice")}
                >
                  <Phone size={18} />
                </button>
                <button
                  type="button"
                  className="icon-button"
                  title={isGroup ? "Group video call" : "Video call"}
                  aria-label={isGroup ? "Group video call" : "Video call"}
                  onClick={() => startCall("video")}
                >
                  <Video size={18} />
                </button>
                <button type="button" className="icon-button" title="Search in chat" aria-label="Search messages" onClick={() => setFindOpen((value) => !value)}><Search size={18} /></button>
                <button type="button" className={headerMenuOpen ? "icon-button active" : "icon-button"} title="More options" aria-label="More options" onClick={() => setHeaderMenuOpen((v) => !v)}><MoreVertical size={18} /></button>
                {headerMenuOpen && (
                  <div className="message-menu" style={{ top: 42, right: 0, minWidth: 195, zIndex: 50 }} onClick={() => setHeaderMenuOpen(false)}>
                    <button type="button" onClick={() => setProfileOpen(true)}><Info size={14} /> Chat details &amp; media</button>
                    <button type="button" onClick={() => setPriorityInboxOpen(true)}><Inbox size={14} /> Priority inbox</button>
                    <button type="button" onClick={() => setTimelineOpen(true)}><CalendarDays size={14} /> Timeline &amp; events</button>
                    <button type="button" onClick={() => setDecisionsOpen(true)}><Vote size={14} /> Polls &amp; decisions</button>
                    <button type="button" onClick={() => { loadScheduledMessages(selected.id); setScheduledListOpen(true); }}><CalendarClock size={14} /> Scheduled ({scheduledItems.length})</button>
                    {pinnedMessages.length > 0 && (
                      <button type="button" onClick={() => setPinnedOpen(true)}><Pin size={14} /> Pinned ({pinnedMessages.length})</button>
                    )}
                    <button type="button" onClick={toggleArchiveConversation}>{selected.is_archived ? <><ArchiveRestore size={14} /> Unarchive chat</> : <><Archive size={14} /> Archive chat</>}</button>
                  </div>
                )}
              </div>
            </header>
            {latestPinned && (
              <div className="pinned-banner">
                <button type="button" className="pinned-banner-jump" onClick={() => jumpToMessage(latestPinned.id)}>
                  <Pin size={14} />
                  <span>
                    <b>Pinned message</b>
                    <small>{latestPinned.content || latestPinned.attachment?.original_filename || "Voice message"}</small>
                  </span>
                </button>
                <button type="button" className="secondary-button" onClick={() => setPinnedOpen(true)}>
                  View all ({pinnedMessages.length})
                </button>
              </div>
            )}
            {error && <div className="chat-alert" role="status"><span>{error}</span><button type="button" onClick={() => setError("")} aria-label="Dismiss error"><X size={15} /></button></div>}
            <div className="chat-body">
              {selected.is_locked && !unlockedChatIds.has(selected.id) ? (
                <div className="welcome-panel" style={{ padding: 24 }}>
                  <div className="welcome-empty-icon"><Lock size={28} /></div>
                  <h2>Locked chat</h2>
                  <p>Enter your PIN to view messages in this conversation.</p>
                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      setUnlockBusy(true);
                      setUnlockError("");
                      try {
                        await api.post(`/conversations/${selected.id}/unlock`, { pin: unlockPin });
                        setUnlockedChatIds((prev) => new Set(prev).add(selected.id));
                        setUnlockPin("");
                      } catch (err) {
                        setUnlockError(err?.response?.data?.detail?.message || "Incorrect PIN.");
                      } finally {
                        setUnlockBusy(false);
                      }
                    }}
                    style={{ display: "flex", flexDirection: "column", gap: 10, width: "100%", maxWidth: 260, marginTop: 12 }}
                  >
                    <input
                      type="password"
                      inputMode="numeric"
                      pattern="\d{4,8}"
                      maxLength={8}
                      required
                      value={unlockPin}
                      onChange={(e) => setUnlockPin(e.target.value.replace(/\D/g, ""))}
                      placeholder="Enter PIN (4–8 digits)"
                      style={{
                        padding: "10px 14px",
                        borderRadius: 10,
                        border: "1px solid var(--wa-border)",
                        background: "var(--wa-surface)",
                        color: "var(--wa-text)",
                        textAlign: "center",
                        letterSpacing: "0.2em",
                      }}
                    />
                    {unlockError && <small style={{ color: "#f87171" }}>{unlockError}</small>}
                    <button type="submit" className="primary-button" disabled={unlockBusy}>
                      {unlockBusy ? "Verifying…" : "Unlock chat"}
                    </button>
                  </form>
                </div>
              ) : (
                <>
                  <MessageList
                    messages={messages}
                    loading={messagesLoading}
                    query={messageSearch}
                    dateQuery={dateSearch}
                    user={user}
                    isGroup={isGroup}
                    onReply={(message) => { setReplyTo(message); setEditing(null); }}
                    onEdit={editMessage}
                    onDelete={deleteMessage}
                    onCopy={copyMessage}
                    onReact={reactToMessage}
                    onRead={markMessageRead}
                    onForward={(message) => setForwardTarget(message)}
                    onPin={togglePinMessage}
                    onSave={toggleSaveMessage}
                    onRevokeAttachment={revokeAttachment}
                    onVotePoll={votePoll}
                    onClosePoll={closePoll}
                    onStopLiveLocation={stopLiveLocation}
                    participants={selected.participant_details || []}
                  />
                  {typingUser && <div className="typing-indicator"><span className="typing-dots"><i /><i /><i /></span>{typingUser} is typing</div>}
                  {connection !== "connected" && <div className="connection-banner">{connection === "reconnecting" ? "Connection interrupted — reconnecting…" : "Connecting to live chat…"}</div>}
                  {(selected.is_blocked_by_me || selected.has_blocked_me) && (
                    <div className="connection-banner blocked-banner" role="status">
                      {selected.is_blocked_by_me
                        ? "You blocked this user. Unblock them in Chat details or Account settings to send messages."
                        : "You cannot send messages to this user."}
                    </div>
                  )}
                </>
              )}
            </div>
            {!(selected.is_locked && !unlockedChatIds.has(selected.id)) && (
            <MessageComposer
              draft={draft}
              onDraftChange={changeDraft}
              onSend={sendMessage}
              connection={connection}
              replyTo={replyTo}
              onClearReply={() => setReplyTo(null)}
              editing={editing}
              onCancelEdit={() => { setEditing(null); setDraft(""); }}
              onUpload={uploadFile}
              onSendVoice={sendVoiceMessage}
              onSendSticker={sendStickerMessage}
              onOpenSchedule={() => setScheduleOpen(true)}
              onOpenLocation={() => setLocationOpen(true)}
              permissions={messagePermissions}
              onPermissionsChange={updateMessagePermissions}
              onCancelUpload={cancelUpload}
              upload={upload}
              disabled={Boolean(selected.is_blocked_by_me || selected.has_blocked_me)}
            />
            )}
          </>
        ) : (
          <div className="welcome-panel">
            <div className="welcome-empty-icon">
              <MessageCircle size={32} />
            </div>
            <h2>Your conversations</h2>
            <p>Select a chat to start messaging.</p>
            {error && <div className="chat-alert" role="status"><span>{error}</span><button type="button" onClick={() => setError("")}><X size={15} /></button></div>}
          </div>
        )}
      </section>
      )}

      {selected && (
        <ProfilePanel
          conversation={selected}
          person={activePerson}
          isOpen={profileOpen}
          onClose={() => setProfileOpen(false)}
          onConversationUpdated={(data) => {
            setSelected((curr) => curr ? { ...curr, disappearing_duration_seconds: data.disappearing_duration_seconds } : curr);
            setConversations((curr) => curr.map((item) => item.id === data.conversation_id
              ? { ...item, disappearing_duration_seconds: data.disappearing_duration_seconds }
              : item));
            notify(
              data.disappearing_duration_seconds
                ? `Disappearing messages are now ON. New messages will disappear after ${formatDisappearingLabel(data.disappearing_duration_seconds)}.`
                : "Disappearing messages are now OFF."
            );
          }}
          onPreferencesUpdated={(prefs) => {
            setSelected((curr) => curr ? { ...curr, preferences: prefs } : curr);
            setConversations((curr) => curr.map((item) => item.id === selected.id ? { ...item, preferences: prefs } : item));
            notify("Personal preferences saved");
          }}
          onSharedThemeUpdated={(data) => {
            setSelected((curr) => curr ? { ...curr, shared_theme: data.shared_theme } : curr);
            setConversations((curr) => curr.map((item) => item.id === data.conversation_id ? { ...item, shared_theme: data.shared_theme } : item));
            notify("Shared chat theme updated for everyone");
          }}
          onBlockChanged={({ is_blocked_by_me }) => {
            setSelected((curr) => curr ? { ...curr, is_blocked_by_me } : curr);
            setConversations((curr) => curr.map((item) => item.id === selected.id ? { ...item, is_blocked_by_me } : item));
            notify(is_blocked_by_me ? "User blocked" : "User unblocked");
          }}
          onLockChanged={({ is_locked }) => {
            setSelected((curr) => curr ? { ...curr, is_locked } : curr);
            setConversations((curr) => curr.map((item) => item.id === selected.id ? { ...item, is_locked } : item));
            setUnlockedChatIds((prev) => {
              const next = new Set(prev);
              next.delete(selected.id);
              return next;
            });
            notify(is_locked ? "Chat locked" : "Chat lock removed");
          }}
        />
      )}
      {settingsOpen && <ProfileSettingsDialog
        user={user}
        onClose={() => setSettingsOpen(false)}
        onUpdated={(updatedUser) => {
          onUserUpdate(updatedUser);
          notify(updatedUser.profile_picture ? "Profile picture updated" : "Profile picture removed");
        }}
      />}
      {groupOpen && <CreateGroupDialog users={users} onSearch={setGroupSearch} onClose={() => setGroupOpen(false)} onCreate={createGroup} error={groupError} />}
      {deleteTarget && <DeleteMessageDialog
        message={deleteTarget}
        canDeleteForEveryone={deleteTarget.sender_id === user.id}
        busy={deleteBusy}
        error={deleteError}
        onClose={() => { if (!deleteBusy) setDeleteTarget(null); }}
        onDelete={confirmDeleteMessage}
      />}
      {scheduleOpen && selected && (
        <ScheduleMessageDialog
          initialContent={draft}
          onClose={() => setScheduleOpen(false)}
          onConfirm={scheduleMessage}
        />
      )}
      {scheduledListOpen && selected && (
        <ScheduledMessagesDialog
          items={scheduledItems}
          onClose={() => setScheduledListOpen(false)}
          onUpdate={updateScheduledMessage}
          onDelete={deleteScheduledMessage}
        />
      )}
      {pinnedOpen && selected && (
        <PinnedMessagesDialog
          items={pinnedMessages}
          onClose={() => setPinnedOpen(false)}
          onJump={jumpToMessage}
          onUnpin={togglePinMessage}
        />
      )}
      {forwardTarget && selected && (
        <ForwardMessageDialog
          message={forwardTarget}
          conversations={conversations}
          currentUserId={user.id}
          currentConversationId={selected.id}
          onClose={() => setForwardTarget(null)}
          onForward={forwardMessage}
        />
      )}
      {savedOpen && (
        <SavedMessagesDialog
          onClose={() => setSavedOpen(false)}
          onJumpToConversation={jumpToSavedConversation}
        />
      )}
      {decisionsOpen && selected && <DecisionsDialog conversation={selected} onClose={() => setDecisionsOpen(false)} />}
      {timelineOpen && selected && <TimelineDialog conversation={selected} onClose={() => setTimelineOpen(false)} />}
      {locationOpen && selected && <LocationPickerDialog onSend={sendLocation} onClose={() => setLocationOpen(false)} />}
      {inviteOpen && <InviteDialog onClose={() => setInviteOpen(false)} />}
      {priorityInboxOpen && <PriorityInboxDialog onClose={() => setPriorityInboxOpen(false)} onJumpToConversation={jumpToSavedConversation} />}
      {globalSearchOpen && (
        <GlobalSearchDialog
          onClose={() => setGlobalSearchOpen(false)}
          onSelectConversation={(convId, msgId) => jumpToSavedConversation(convId, msgId)}
          onSelectUser={(person) => openUser(person)}
        />
      )}
      {updatesOpen && <UpdatesDialog currentUser={user} onClose={() => setUpdatesOpen(false)} />}
      {storageOpen && <StorageManagerDialog onClose={() => setStorageOpen(false)} />}
      {toast && <div className="toast-notice" role="status"><span className="toast-check">✓</span>{toast}</div>}
    </main>
  );
}
