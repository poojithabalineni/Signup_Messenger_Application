import { useCallback, useEffect, useRef, useState } from "react";
import { GripHorizontal, Maximize2, Mic, MicOff, Minimize2, Phone, PhoneOff, RefreshCw, Video, VideoOff, Volume2 } from "lucide-react";
import Avatar from "./Avatar";

function formatDuration(sec) {
  const m = Math.floor(sec / 60).toString().padStart(2, "0");
  const s = (sec % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
}

export default function CallOverlay({
  call,
  direction, // incoming | outgoing
  localStream,
  remoteStream,
  connectionState,
  minimized = false,
  error = "",
  onToggleMinimize,
  onAccept,
  onDecline,
  onEnd,
  onSwitchCamera,
}) {
  const [muted, setMuted] = useState(false);
  const [cameraOff, setCameraOff] = useState(false);
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [pos, setPos] = useState({ x: Math.max(16, window.innerWidth - 360), y: 72 });
  const dragRef = useRef({ active: false, dx: 0, dy: 0 });
  const localRef = useRef(null);
  const remoteVideoRef = useRef(null);
  const remoteAudioRef = useRef(null);

  // Reset mute/camera UI state whenever a new call session begins.
  useEffect(() => {
    setMuted(false);
    setCameraOff(false);
    setAudioBlocked(false);
  }, [call?.id]);

  // Attach local camera preview (always muted to prevent feedback echo).
  useEffect(() => {
    const el = localRef.current;
    if (!el || !localStream) return;
    el.srcObject = localStream;
    el.muted = true;
    el.play().catch((err) => {
      console.warn("[WebRTC] Local video preview play() rejected:", err);
    });
  }, [localStream, minimized]);

  // Dedicated persistent remote audio playback — NEVER unmounts when minimized or during video calls.
  const tryPlayRemoteAudio = useCallback(() => {
    const audioEl = remoteAudioRef.current;
    if (!audioEl || !remoteStream) return;
    const audioTracks = remoteStream.getAudioTracks();
    if (audioTracks.length === 0) return;

    audioEl.srcObject = new MediaStream(audioTracks);
    audioEl.muted = false;
    audioEl.volume = 1.0;
    const playPromise = audioEl.play();
    if (playPromise && typeof playPromise.then === "function") {
      playPromise
        .then(() => setAudioBlocked(false))
        .catch((err) => {
          console.warn("[WebRTC] Remote audio autoplay blocked by browser:", err);
          setAudioBlocked(true);
        });
    }
  }, [remoteStream]);

  useEffect(() => {
    tryPlayRemoteAudio();
  }, [tryPlayRemoteAudio]);

  // Attach remote video tracks to a muted <video> element (audio plays cleanly through remoteAudioRef).
  useEffect(() => {
    const videoEl = remoteVideoRef.current;
    if (!videoEl || !remoteStream) return;
    const videoTracks = remoteStream.getVideoTracks();
    if (videoTracks.length === 0) return;

    videoEl.srcObject = new MediaStream(videoTracks);
    videoEl.muted = true;
    videoEl.play().catch((err) => {
      console.warn("[WebRTC] Remote video play() rejected:", err);
    });
  }, [remoteStream, minimized]);

  useEffect(() => {
    if (call?.status !== "connected" && call?.status !== "accepted") {
      setElapsed(0);
      return undefined;
    }
    const timer = setInterval(() => setElapsed((e) => e + 1), 1000);
    return () => clearInterval(timer);
  }, [call?.status]);

  // Subtle incoming ringtone (safe against browser autoplay blocks).
  useEffect(() => {
    if (direction !== "incoming" || call?.status !== "ringing") return undefined;
    let ctx;
    let interval;
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        ctx = new AudioCtx();
        const ring = () => {
          try {
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.type = "sine";
            osc.frequency.value = 440;
            gain.gain.setValueAtTime(0.08, ctx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.55);
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.start();
            osc.stop(ctx.currentTime + 0.6);
          } catch (err) {
            console.warn("[WebRTC] Ringtone playback blocked:", err);
          }
        };
        ring();
        interval = setInterval(ring, 2000);
      }
    } catch (err) {
      console.warn("[WebRTC] AudioContext unavailable:", err);
    }
    return () => {
      if (interval) clearInterval(interval);
      if (ctx) ctx.close().catch(() => {});
    };
  }, [direction, call?.status]);

  if (!call) return null;

  const isVideo = call.call_type === "video";
  const isIncomingRinging = direction === "incoming" && call.status === "ringing";
  const peer = direction === "incoming" ? call.caller : call.callee;
  const peerName = peer?.full_name || peer?.username || "Participant";

  const toggleMute = () => {
    const next = !muted;
    setMuted(next);
    localStream?.getAudioTracks().forEach((t) => {
      t.enabled = !next;
    });
  };

  const toggleCamera = () => {
    const next = !cameraOff;
    setCameraOff(next);
    localStream?.getVideoTracks().forEach((t) => {
      t.enabled = !next;
    });
  };

  const startDrag = (e) => {
    dragRef.current = { active: true, dx: e.clientX - pos.x, dy: e.clientY - pos.y };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const onDrag = (e) => {
    if (!dragRef.current.active) return;
    const maxX = Math.max(8, window.innerWidth - (minimized ? 260 : 340));
    const maxY = Math.max(8, window.innerHeight - 80);
    setPos({
      x: Math.min(maxX, Math.max(8, e.clientX - dragRef.current.dx)),
      y: Math.min(maxY, Math.max(8, e.clientY - dragRef.current.dy)),
    });
  };

  const endDrag = () => {
    dragRef.current.active = false;
  };

  const statusLabel =
    isIncomingRinging ? `Incoming ${call.call_type} call…`
      : call.status === "ringing" ? "Ringing…"
        : call.status === "connecting" || connectionState === "connecting" ? "Connecting…"
          : connectionState === "disconnected" ? "Reconnecting…"
            : call.status === "accepted" || call.status === "connected" ? formatDuration(elapsed)
              : call.status;

  // Persistent hidden audio element stays mounted in both full and minimized modes for voice & video calls.
  const remoteAudioElement = <audio ref={remoteAudioRef} autoPlay playsInline style={{ display: "none" }} />;

  if (minimized && !isIncomingRinging) {
    return (
      <>
        {remoteAudioElement}
        <div
          role="dialog"
          aria-label="Minimized active call"
          style={{
            position: "fixed",
            left: pos.x,
            top: pos.y,
            zIndex: 10040,
            display: "flex",
            alignItems: "center",
            gap: 10,
            padding: "8px 12px",
            borderRadius: 999,
            background: "rgba(15, 23, 42, 0.94)",
            color: "#f8fafc",
            border: "1px solid rgba(99, 102, 241, 0.55)",
            boxShadow: "0 14px 36px rgba(0, 0, 0, 0.45)",
            cursor: "grab",
            touchAction: "none",
            backdropFilter: "blur(10px)",
          }}
          onPointerDown={startDrag}
          onPointerMove={onDrag}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
        >
          {peer && <Avatar person={peer} className="sender-avatar" />}
          <div style={{ display: "flex", flexDirection: "column", lineHeight: 1.2 }}>
            <strong style={{ fontSize: 13 }}>{peerName}</strong>
            <small style={{ fontSize: 11, color: "#94a3b8" }}>{statusLabel}</small>
          </div>
          {audioBlocked && (
            <button
              type="button"
              className="primary-button"
              style={{ padding: "4px 8px", fontSize: 11 }}
              onClick={(e) => { e.stopPropagation(); tryPlayRemoteAudio(); }}
            >
              <Volume2 size={13} /> Audio
            </button>
          )}
          <button type="button" className="icon-button" style={{ color: "#f8fafc" }} onClick={(e) => { e.stopPropagation(); toggleMute(); }} title={muted ? "Unmute" : "Mute"}>
            {muted ? <MicOff size={15} /> : <Mic size={15} />}
          </button>
          <button type="button" className="icon-button" style={{ color: "#f8fafc" }} onClick={(e) => { e.stopPropagation(); onToggleMinimize?.(); }} title="Expand call window">
            <Maximize2 size={15} />
          </button>
          <button type="button" className="icon-button" style={{ color: "#ef4444" }} onClick={(e) => { e.stopPropagation(); onEnd?.(); }} title="End call">
            <PhoneOff size={15} />
          </button>
        </div>
      </>
    );
  }

  return (
    <>
      {remoteAudioElement}
      <section
        role="dialog"
        aria-label={isIncomingRinging ? "Incoming call" : "Active call window"}
        style={{
          position: "fixed",
          left: pos.x,
          top: pos.y,
          zIndex: 10040,
          width: isVideo && !isIncomingRinging ? 380 : 320,
          maxWidth: "calc(100vw - 16px)",
          borderRadius: 16,
          background: "rgba(15, 23, 42, 0.96)",
          color: "#f8fafc",
          border: "1px solid rgba(99, 102, 241, 0.45)",
          boxShadow: "0 20px 50px rgba(0, 0, 0, 0.5)",
          overflow: "hidden",
          backdropFilter: "blur(12px)",
        }}
      >
        <div
          onPointerDown={startDrag}
          onPointerMove={onDrag}
          onPointerUp={endDrag}
          onPointerCancel={endDrag}
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            padding: "8px 12px",
            background: "rgba(30, 41, 59, 0.9)",
            cursor: "grab",
            touchAction: "none",
            userSelect: "none",
          }}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12, letterSpacing: "0.06em", color: "#cbd5e1" }}>
            <GripHorizontal size={14} /> {isVideo ? "VIDEO CALL" : "VOICE CALL"}
          </span>
          {!isIncomingRinging && (
            <button
              type="button"
              className="icon-button"
              style={{ color: "#cbd5e1", width: 26, height: 26 }}
              onClick={onToggleMinimize}
              title="Minimize call"
              aria-label="Minimize call"
            >
              <Minimize2 size={14} />
            </button>
          )}
        </div>

        <div style={{ padding: 16, textAlign: "center" }}>
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 6 }}>
            {peer && <Avatar person={peer} className="header-avatar" />}
            <strong style={{ fontSize: 16 }}>{peerName}</strong>
            <small style={{ color: isIncomingRinging ? "#34d399" : "#94a3b8" }}>{statusLabel}</small>
          </div>

          {error && <p className="form-error" style={{ marginTop: 8, fontSize: 12 }}>{error}</p>}

          {audioBlocked && !isIncomingRinging && (
            <button
              type="button"
              className="primary-button"
              style={{ marginTop: 10, fontSize: 12 }}
              onClick={tryPlayRemoteAudio}
            >
              <Volume2 size={14} /> Tap to Enable Audio
            </button>
          )}

          {isVideo && !isIncomingRinging && (
            <div style={{ position: "relative", background: "#020617", borderRadius: 12, overflow: "hidden", height: 210, margin: "12px 0" }}>
              <video ref={remoteVideoRef} autoPlay playsInline muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
              <video
                ref={localRef}
                autoPlay
                playsInline
                muted
                style={{
                  position: "absolute",
                  right: 8,
                  bottom: 8,
                  width: 88,
                  height: 66,
                  borderRadius: 8,
                  objectFit: "cover",
                  border: "1px solid rgba(255,255,255,0.45)",
                }}
              />
            </div>
          )}

          <div style={{ display: "flex", justifyContent: "center", gap: 8, flexWrap: "wrap", marginTop: 12 }}>
            {isIncomingRinging ? (
              <>
                <button type="button" className="primary-button" onClick={onAccept}>
                  <Phone size={15} /> Accept
                </button>
                <button type="button" className="remove-photo" onClick={onDecline}>
                  <PhoneOff size={15} /> Decline
                </button>
              </>
            ) : (
              <>
                <button type="button" className="secondary-button" onClick={toggleMute} title={muted ? "Unmute" : "Mute"}>
                  {muted ? <MicOff size={15} /> : <Mic size={15} />}
                </button>
                {isVideo && (
                  <>
                    <button type="button" className="secondary-button" onClick={toggleCamera} title={cameraOff ? "Camera On" : "Camera Off"}>
                      {cameraOff ? <VideoOff size={15} /> : <Video size={15} />}
                    </button>
                    <button type="button" className="secondary-button" onClick={onSwitchCamera} title="Switch camera">
                      <RefreshCw size={15} />
                    </button>
                  </>
                )}
                <button type="button" className="remove-photo" onClick={onEnd}>
                  <PhoneOff size={15} /> End
                </button>
              </>
            )}
          </div>
        </div>
      </section>
    </>
  );
}
