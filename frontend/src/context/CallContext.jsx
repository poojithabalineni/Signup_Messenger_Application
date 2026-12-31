import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import api from "../api";
import CallOverlay from "../components/CallOverlay";

const CallContext = createContext(null);

export function useCall() {
  return useContext(CallContext);
}

function buildUserWsUrl(token) {
  const protocol = window.location.protocol === "https:" ? "wss" : "ws";
  return `${protocol}://${window.location.host}/ws/user?token=${encodeURIComponent(token)}`;
}

function formatMediaError(err) {
  if (!err) return "Could not access microphone or camera.";
  const name = err.name || "";
  if (name === "NotAllowedError" || name === "PermissionDeniedError") {
    return "Microphone/camera permission was denied. Please allow access in your browser settings and try again.";
  }
  if (name === "NotFoundError" || name === "DevicesNotFoundError") {
    return "No microphone or camera device was found on this device.";
  }
  if (name === "NotReadableError" || name === "TrackStartError") {
    return "Microphone or camera is already in use by another app or tab.";
  }
  if (err.response?.data?.detail?.message) {
    return err.response.data.detail.message;
  }
  return err.message || "Could not start or accept call.";
}

export function CallProvider({ user, children }) {
  const [activeCall, setActiveCall] = useState(null);
  const [callDirection, setCallDirection] = useState(null); // incoming | outgoing
  const [localStream, setLocalStream] = useState(null);
  const [remoteStream, setRemoteStream] = useState(null);
  const [rtcState, setRtcState] = useState("new");
  const [minimized, setMinimized] = useState(false);
  const [callError, setCallError] = useState("");
  const [missedNotice, setMissedNotice] = useState("");

  const wsRef = useRef(null);
  const pcRef = useRef(null);
  const localStreamRef = useRef(null);
  const remoteStreamRef = useRef(null);
  const activeCallRef = useRef(null);
  const seenIncomingRef = useRef(new Set());
  const pendingIceRef = useRef([]);
  const facingModeRef = useRef("user");

  useEffect(() => {
    activeCallRef.current = activeCall;
  }, [activeCall]);

  const sendSignal = useCallback((eventName, data) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ event: eventName, data }));
    } else {
      console.warn("[WebRTC] Cannot send signaling event (WS not open):", eventName);
    }
  }, []);

  const cleanupCallMedia = useCallback(() => {
    if (pcRef.current) {
      pcRef.current.ontrack = null;
      pcRef.current.onicecandidate = null;
      pcRef.current.onconnectionstatechange = null;
      pcRef.current.oniceconnectionstatechange = null;
      pcRef.current.close();
      pcRef.current = null;
    }
    if (localStreamRef.current) {
      localStreamRef.current.getTracks().forEach((t) => t.stop());
      localStreamRef.current = null;
      setLocalStream(null);
    }
    if (remoteStreamRef.current) {
      remoteStreamRef.current.getTracks().forEach((t) => t.stop());
      remoteStreamRef.current = null;
    }
    pendingIceRef.current = [];
    setRemoteStream(null);
    setRtcState("new");
    setMinimized(false);
  }, []);

  const setupPeerConnection = useCallback(async (callType, callId, convId, peerId) => {
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      throw new Error(
        "Microphone/camera access requires HTTPS. Open this app via https://<LAN-IP>:5443."
      );
    }

    // Ensure no stale peer connection remains before creating a new one.
    if (pcRef.current) {
      pcRef.current.close();
      pcRef.current = null;
    }

    let iceServers = [{ urls: ["stun:stun.l.google.com:19302"] }];
    try {
      const { data } = await api.get("/calls/ice-servers");
      if (data.ice_servers?.length) iceServers = data.ice_servers;
    } catch (err) {
      console.warn("[WebRTC] Failed to fetch ICE servers, falling back to default STUN:", err);
    }

    const constraints = {
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
      video: callType === "video" ? { facingMode: facingModeRef.current } : false,
    };

    const stream = await navigator.mediaDevices.getUserMedia(constraints);
    stream.getAudioTracks().forEach((t) => {
      t.enabled = true;
    });
    localStreamRef.current = stream;
    setLocalStream(stream);

    // Maintain a dedicated remote MediaStream so audio & video tracks arriving separately
    // (common on Safari/WebKit) are both preserved and trigger React updates cleanly.
    const incomingStream = new MediaStream();
    remoteStreamRef.current = incomingStream;

    const pc = new RTCPeerConnection({ iceServers });
    pcRef.current = pc;

    stream.getTracks().forEach((track) => {
      pc.addTrack(track, stream);
    });

    pc.ontrack = (event) => {
      const track = event.track;
      const target = remoteStreamRef.current || new MediaStream();
      remoteStreamRef.current = target;

      if (!target.getTracks().some((t) => t.id === track.id)) {
        target.addTrack(track);
      }
      // Also merge any extra tracks bundled inside event.streams[0]
      if (event.streams && event.streams[0]) {
        event.streams[0].getTracks().forEach((t) => {
          if (!target.getTracks().some((existing) => existing.id === t.id)) {
            target.addTrack(t);
          }
        });
      }
      track.enabled = true;
      // Pass a fresh MediaStream wrapper so <audio>/<video> effects always re-attach on new tracks.
      setRemoteStream(new MediaStream(target.getTracks()));
    };

    pc.onicecandidate = (event) => {
      if (event.candidate) {
        sendSignal("call.ice", {
          call_id: callId,
          conversation_id: convId,
          to_user_id: peerId,
          candidate: event.candidate,
        });
      }
    };

    pc.oniceconnectionstatechange = () => {
      if (pc.iceConnectionState === "failed") {
        setCallError("Connection lost. If calling across different networks, configure a TURN server.");
      }
    };

    pc.onconnectionstatechange = () => {
      setRtcState(pc.connectionState);
      if (pc.connectionState === "connected" || pc.connectionState === "failed") {
        api.post(`/calls/${callId}/state`, { status: pc.connectionState }).catch((err) => {
          console.warn("[WebRTC] Failed to sync call state:", err);
        });
      }
    };
    return pc;
  }, [sendSignal]);

  const flushPendingIce = useCallback(async () => {
    if (!pcRef.current || !pendingIceRef.current.length) return;
    const queue = pendingIceRef.current.splice(0, pendingIceRef.current.length);
    for (const candidate of queue) {
      try {
        await pcRef.current.addIceCandidate(new RTCIceCandidate(candidate));
      } catch (err) {
        console.warn("[WebRTC] Failed to add queued ICE candidate:", err);
      }
    }
  }, []);

  // Global per-user WebSocket (active across ALL routes and conversations)
  useEffect(() => {
    if (!user?.id) return undefined;
    let closed = false;
    let reconnectTimer;
    let pingTimer;

    const connect = () => {
      const token = localStorage.getItem("lan_access_token");
      if (!token || closed) return;
      const ws = new WebSocket(buildUserWsUrl(token));
      wsRef.current = ws;

      ws.onopen = () => {
        pingTimer = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ event: "ping", data: {} }));
          }
        }, 25000);
      };

      ws.onmessage = async (event) => {
        let payload;
        try {
          payload = JSON.parse(event.data);
        } catch (err) {
          console.warn("[WebRTC] Invalid WS JSON payload:", err);
          return;
        }
        const data = payload?.data || {};

        if (payload.event === "call.incoming" && data.id) {
          if (seenIncomingRef.current.has(data.id)) return;
          seenIncomingRef.current.add(data.id);
          if (activeCallRef.current && activeCallRef.current.id !== data.id) return;
          setCallError("");
          setMinimized(false);
          setActiveCall(data);
          setCallDirection("incoming");
        } else if (payload.event === "call.missed") {
          setMissedNotice(data.message || "Missed call");
          setTimeout(() => setMissedNotice(""), 6000);
        } else if (payload.event === "call.accepted" && data.id) {
          const curr = activeCallRef.current;
          if (!curr || curr.id !== data.id) return;
          setActiveCall(data);
          // Caller creates the SDP offer once accepted
          if (curr.caller_id === user.id && pcRef.current && pcRef.current.signalingState === "stable") {
            try {
              const offer = await pcRef.current.createOffer({
                offerToReceiveAudio: true,
                offerToReceiveVideo: data.call_type === "video",
              });
              await pcRef.current.setLocalDescription(offer);
              sendSignal("call.offer", {
                call_id: data.id,
                conversation_id: data.conversation_id,
                to_user_id: data.callee_id,
                sdp: offer,
              });
            } catch (err) {
              console.error("[WebRTC] Failed to create/send SDP offer:", err);
              setCallError("Failed to establish call connection.");
            }
          }
        } else if (payload.event === "call.state" && data.id) {
          setActiveCall((curr) => (curr && curr.id === data.id ? data : curr));
        } else if ((payload.event === "call.declined" || payload.event === "call.ended") && data.id) {
          setActiveCall((curr) => {
            if (curr && curr.id === data.id) {
              cleanupCallMedia();
              setCallDirection(null);
              return null;
            }
            return curr;
          });
        } else if (payload.event === "call.offer" && pcRef.current && data.sdp) {
          try {
            await pcRef.current.setRemoteDescription(new RTCSessionDescription(data.sdp));
            await flushPendingIce();
            const answer = await pcRef.current.createAnswer();
            await pcRef.current.setLocalDescription(answer);
            sendSignal("call.answer", {
              call_id: data.call_id,
              conversation_id: data.conversation_id,
              to_user_id: data.from_user_id,
              sdp: answer,
            });
          } catch (err) {
            console.error("[WebRTC] Failed to handle SDP offer:", err);
            setCallError("Failed to answer incoming call stream.");
          }
        } else if (payload.event === "call.answer" && pcRef.current && data.sdp) {
          try {
            await pcRef.current.setRemoteDescription(new RTCSessionDescription(data.sdp));
            await flushPendingIce();
          } catch (err) {
            console.error("[WebRTC] Failed to set remote SDP answer:", err);
          }
        } else if (payload.event === "call.ice" && data.candidate) {
          if (pcRef.current && pcRef.current.remoteDescription) {
            pcRef.current.addIceCandidate(new RTCIceCandidate(data.candidate)).catch((err) => {
              console.warn("[WebRTC] Failed to add ICE candidate:", err);
            });
          } else {
            pendingIceRef.current.push(data.candidate);
          }
        }
      };

      ws.onclose = () => {
        if (pingTimer) clearInterval(pingTimer);
        if (!closed) reconnectTimer = setTimeout(connect, 3000);
      };
    };

    connect();
    return () => {
      closed = true;
      if (pingTimer) clearInterval(pingTimer);
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (wsRef.current) wsRef.current.close();
      wsRef.current = null;
      cleanupCallMedia();
    };
  }, [user?.id, cleanupCallMedia, flushPendingIce, sendSignal]);

  const startCall = useCallback(async (conversationId, callType = "voice") => {
    setCallError("");
    try {
      const { data } = await api.post(`/conversations/${conversationId}/calls`, { call_type: callType });
      seenIncomingRef.current.add(data.id);
      setMinimized(false);
      setActiveCall(data);
      setCallDirection("outgoing");
      await setupPeerConnection(callType, data.id, data.conversation_id, data.callee_id);
      return data;
    } catch (err) {
      const msg = formatMediaError(err);
      console.error("[WebRTC] startCall failed:", err);
      setCallError(msg);
      cleanupCallMedia();
      setActiveCall(null);
      setCallDirection(null);
      throw err;
    }
  }, [setupPeerConnection, cleanupCallMedia]);

  const acceptCall = useCallback(async () => {
    const curr = activeCallRef.current;
    if (!curr) return;
    setCallError("");
    try {
      await setupPeerConnection(curr.call_type, curr.id, curr.conversation_id, curr.caller_id);
      const { data } = await api.post(`/calls/${curr.id}/accept`);
      setActiveCall(data);
    } catch (err) {
      const msg = formatMediaError(err);
      console.error("[WebRTC] acceptCall failed:", err);
      setCallError(msg);
      cleanupCallMedia();
    }
  }, [setupPeerConnection, cleanupCallMedia]);

  const declineCall = useCallback(async () => {
    const curr = activeCallRef.current;
    if (!curr) return;
    try {
      await api.post(`/calls/${curr.id}/decline`);
    } catch (err) {
      console.warn("[WebRTC] declineCall API failed:", err);
    }
    setActiveCall(null);
    setCallDirection(null);
    cleanupCallMedia();
  }, [cleanupCallMedia]);

  const endCall = useCallback(async () => {
    const curr = activeCallRef.current;
    if (!curr) return;
    try {
      await api.post(`/calls/${curr.id}/end`);
    } catch (err) {
      console.warn("[WebRTC] endCall API failed:", err);
    }
    setActiveCall(null);
    setCallDirection(null);
    cleanupCallMedia();
  }, [cleanupCallMedia]);

  const switchCamera = useCallback(async () => {
    if (!localStreamRef.current || !pcRef.current) return;
    facingModeRef.current = facingModeRef.current === "user" ? "environment" : "user";
    try {
      const nextStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: facingModeRef.current },
      });
      const newTrack = nextStream.getVideoTracks()[0];
      const sender = pcRef.current.getSenders().find((s) => s.track?.kind === "video");
      if (sender && newTrack) {
        await sender.replaceTrack(newTrack);
        localStreamRef.current.getVideoTracks().forEach((t) => t.stop());
        const combined = new MediaStream([...localStreamRef.current.getAudioTracks(), newTrack]);
        localStreamRef.current = combined;
        setLocalStream(combined);
      }
    } catch (err) {
      console.warn("[WebRTC] switchCamera failed:", err);
      setCallError("No alternate camera available.");
    }
  }, []);

  return (
    <CallContext.Provider
      value={{
        activeCall,
        callDirection,
        rtcState,
        callError,
        startCall,
        acceptCall,
        declineCall,
        endCall,
        switchCamera,
      }}
    >
      {children}
      {user && activeCall && (
        <CallOverlay
          call={activeCall}
          direction={callDirection}
          localStream={localStream}
          remoteStream={remoteStream}
          connectionState={rtcState}
          minimized={minimized}
          error={callError}
          onToggleMinimize={() => setMinimized((m) => !m)}
          onAccept={acceptCall}
          onDecline={declineCall}
          onEnd={endCall}
          onSwitchCamera={switchCamera}
        />
      )}
      {missedNotice && (
        <div
          className="toast-notice"
          role="status"
          style={{ position: "fixed", bottom: 24, left: "50%", transform: "translateX(-50%)", zIndex: 10050 }}
        >
          {missedNotice}
        </div>
      )}
    </CallContext.Provider>
  );
}
