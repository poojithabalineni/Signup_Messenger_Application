import { useCallback, useEffect, useRef, useState } from "react";
import {
  Camera,
  RotateCcw,
  Send,
  Square,
  SwitchCamera,
  Upload,
  Video,
  X,
  Zap,
  ZapOff,
} from "lucide-react";

function pickVideoMime() {
  if (typeof MediaRecorder === "undefined") return "";
  const candidates = ["video/webm;codecs=vp8,opus", "video/webm", "video/mp4"];
  return candidates.find((t) => MediaRecorder.isTypeSupported?.(t)) || "";
}

function extForVideo(mime = "") {
  return mime.includes("mp4") ? ".mp4" : ".webm";
}

function formatTimer(sec = 0) {
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

/**
 * Responsive Camera & Video Capture Modal (Desktop webcam + Mobile front/rear camera).
 * Strictly starts tracks only while open, stops all tracks on close/unmount,
 * supports optional flash/torch where hardware allows, and provides a native
 * capture/gallery fallback when permissions are denied or no camera exists.
 */
export default function CameraCaptureDialog({ onSendFile, onClose, onFallbackUpload }) {
  const [mode, setMode] = useState("photo"); // photo | video
  const [facing, setFacing] = useState("environment"); // environment | user
  const [streamReady, setStreamReady] = useState(false);
  const [cameraError, setCameraError] = useState("");
  const [torchSupported, setTorchSupported] = useState(false);
  const [torchOn, setTorchOn] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recordSec, setRecordSec] = useState(0);
  const [captured, setCaptured] = useState(null); // { file, url, kind }
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");

  const videoRef = useRef(null);
  const streamRef = useRef(null);
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);
  const timerRef = useRef(null);
  const nativePhotoRef = useRef(null);
  const nativeVideoRef = useRef(null);

  const stopStream = useCallback(() => {
    clearInterval(timerRef.current);
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      try { recorderRef.current.stop(); } catch { /* ignore */ }
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setStreamReady(false);
    setTorchOn(false);
    setTorchSupported(false);
    setRecording(false);
  }, []);

  const startStream = useCallback(async (targetFacing, targetMode) => {
    stopStream();
    setCameraError("");
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError("Camera preview requires HTTPS or a supported browser. Use Native Camera or upload a file below.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: targetFacing } },
        audio: targetMode === "video",
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => {});
      }
      const vTrack = stream.getVideoTracks()[0];
      const caps = vTrack?.getCapabilities?.();
      setTorchSupported(Boolean(caps?.torch));
      setStreamReady(true);
    } catch (err) {
      const name = err?.name || "";
      if (name === "NotAllowedError" || name === "SecurityError") {
        setCameraError("Camera permission was denied. Allow camera access in your browser settings or upload existing media.");
      } else if (name === "NotFoundError") {
        setCameraError("No camera was detected on this device. You can upload photos or videos from your files instead.");
      } else {
        setCameraError("Could not start the camera. Try using Native Camera or uploading a file.");
      }
    }
  }, [stopStream]);

  useEffect(() => {
    if (!captured) {
      startStream(facing, mode);
    }
    return () => stopStream();
  }, [captured, facing, mode, startStream, stopStream]);

  useEffect(() => {
    return () => {
      if (captured?.url) URL.revokeObjectURL(captured.url);
    };
  }, [captured?.url]);

  const toggleTorch = async () => {
    const vTrack = streamRef.current?.getVideoTracks()?.[0];
    if (!vTrack || !torchSupported) return;
    const next = !torchOn;
    try {
      await vTrack.applyConstraints({ advanced: [{ torch: next }] });
      setTorchOn(next);
    } catch { /* unsupported at runtime */ }
  };

  const capturePhoto = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext("2d");
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      if (!blob) return;
      const file = new File([blob], `camera-photo-${Date.now()}.jpg`, { type: "image/jpeg" });
      const url = URL.createObjectURL(blob);
      stopStream();
      setCaptured({ file, url, kind: "image" });
    }, "image/jpeg", 0.92);
  };

  const toggleRecordVideo = () => {
    if (recording) {
      if (recorderRef.current && recorderRef.current.state !== "inactive") {
        recorderRef.current.stop();
      }
      return;
    }
    const stream = streamRef.current;
    if (!stream || typeof MediaRecorder === "undefined") {
      setCameraError("Video recording is not supported in this browser. Try Native Video below.");
      return;
    }
    const mimeType = pickVideoMime();
    const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    recorderRef.current = recorder;
    chunksRef.current = [];
    setRecordSec(0);
    setRecording(true);
    recorder.ondataavailable = (e) => {
      if (e.data && e.data.size > 0) chunksRef.current.push(e.data);
    };
    recorder.onstop = () => {
      clearInterval(timerRef.current);
      setRecording(false);
      const finalMime = recorder.mimeType || mimeType || "video/webm";
      const blob = new Blob(chunksRef.current, { type: finalMime });
      chunksRef.current = [];
      if (blob.size === 0) return;
      const file = new File([blob], `camera-video-${Date.now()}${extForVideo(finalMime)}`, { type: finalMime });
      const url = URL.createObjectURL(blob);
      stopStream();
      setCaptured({ file, url, kind: "video" });
    };
    recorder.start(250);
    timerRef.current = setInterval(() => setRecordSec((s) => s + 1), 1000);
  };

  const handleNativeCapture = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    stopStream();
    const url = URL.createObjectURL(file);
    setCaptured({ file, url, kind: file.type.startsWith("video/") ? "video" : "image" });
  };

  const retake = () => {
    if (captured?.url) URL.revokeObjectURL(captured.url);
    setCaptured(null);
    setSendError("");
  };

  const handleSend = async () => {
    if (!captured?.file || sending) return;
    setSending(true);
    setSendError("");
    try {
      await onSendFile(captured.file);
      stopStream();
      onClose?.();
    } catch (err) {
      setSendError(err?.response?.data?.detail?.message || "Upload failed. Please try again.");
    } finally {
      setSending(false);
    }
  };

  const handleClose = () => {
    stopStream();
    onClose?.();
  };

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Camera Capture"
      onClick={handleClose}
      style={{ zIndex: 130, padding: 8 }}
    >
      <section
        className="group-modal"
        onClick={(e) => e.stopPropagation()}
        style={{
          width: "min(540px, calc(100vw - 16px))",
          maxHeight: "calc(100dvh - 16px)",
          background: "#0b141a",
          color: "#e9edef",
          padding: 12,
          display: "flex",
          flexDirection: "column",
          gap: 10,
        }}
      >
        <header style={{ display: "flex", alignItems: "center", justifyContent: "space-between", paddingBottom: 6 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <Camera size={18} color="#00a884" />
            <strong style={{ fontSize: 15 }}>{captured ? "Preview" : mode === "photo" ? "Camera" : "Record Video"}</strong>
            {streamReady && !captured && (
              <span style={{ fontSize: 10.5, padding: "2px 7px", borderRadius: 999, background: recording ? "rgba(239,68,68,0.22)" : "rgba(0,168,132,0.2)", color: recording ? "#f87171" : "#34d399" }}>
                {recording ? `REC ${formatTimer(recordSec)}` : "LIVE"}
              </span>
            )}
          </div>
          <div style={{ display: "flex", gap: 4 }}>
            {!captured && torchSupported && (
              <button type="button" className="icon-button" style={{ color: "#e9edef" }} onClick={toggleTorch} aria-label="Toggle flash">
                {torchOn ? <Zap size={18} color="#facc15" /> : <ZapOff size={18} />}
              </button>
            )}
            {!captured && !cameraError && (
              <button
                type="button"
                className="icon-button"
                style={{ color: "#e9edef" }}
                onClick={() => setFacing((f) => (f === "environment" ? "user" : "environment"))}
                title="Switch camera"
                aria-label="Switch front or rear camera"
              >
                <SwitchCamera size={18} />
              </button>
            )}
            <button type="button" className="icon-button" style={{ color: "#e9edef" }} onClick={handleClose} aria-label="Close camera">
              <X size={19} />
            </button>
          </div>
        </header>

        {/* Native mobile capture inputs */}
        <input ref={nativePhotoRef} type="file" accept="image/*" capture={facing} hidden onChange={handleNativeCapture} />
        <input ref={nativeVideoRef} type="file" accept="video/*" capture={facing} hidden onChange={handleNativeCapture} />

        {/* Viewfinder / Preview */}
        <div style={{ position: "relative", borderRadius: 12, overflow: "hidden", background: "#000", aspectRatio: "4 / 3", maxHeight: "55dvh", display: "flex", alignItems: "center", justifyContent: "center" }}>
          {captured ? (
            captured.kind === "video" ? (
              <video src={captured.url} controls playsInline style={{ width: "100%", height: "100%", objectFit: "contain" }} />
            ) : (
              <img src={captured.url} alt="Captured preview" style={{ width: "100%", height: "100%", objectFit: "contain" }} />
            )
          ) : cameraError ? (
            <div style={{ padding: 20, textAlign: "center", display: "flex", flexDirection: "column", gap: 12, alignItems: "center" }}>
              <small style={{ color: "#fca5a5", lineHeight: 1.5 }}>{cameraError}</small>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", justifyContent: "center" }}>
                <button type="button" className="primary-button" onClick={() => nativePhotoRef.current?.click()} style={{ padding: "7px 12px", fontSize: 12 }}>
                  <Camera size={14} /> Native Photo
                </button>
                <button type="button" className="secondary-button" onClick={() => nativeVideoRef.current?.click()} style={{ padding: "7px 12px", fontSize: 12 }}>
                  <Video size={14} /> Native Video
                </button>
                <button type="button" className="secondary-button" onClick={() => { handleClose(); onFallbackUpload?.(); }} style={{ padding: "7px 12px", fontSize: 12 }}>
                  <Upload size={14} /> Upload Media
                </button>
              </div>
            </div>
          ) : (
            <video ref={videoRef} playsInline muted style={{ width: "100%", height: "100%", objectFit: "cover" }} />
          )}
        </div>

        {sendError && <p className="form-error" role="alert" style={{ margin: 0 }}>{sendError}</p>}

        {/* Controls */}
        {captured ? (
          <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
            <button type="button" className="secondary-button" disabled={sending} onClick={retake}>
              <RotateCcw size={15} /> Retake
            </button>
            <button type="button" className="primary-button" disabled={sending} onClick={handleSend}>
              <Send size={15} /> {sending ? "Sending…" : "Send"}
            </button>
          </div>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 10 }}>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" className={`filter-tab ${mode === "photo" ? "active" : ""}`} disabled={recording} onClick={() => setMode("photo")}>Photo</button>
              <button type="button" className={`filter-tab ${mode === "video" ? "active" : ""}`} disabled={recording} onClick={() => setMode("video")}>Video</button>
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
              {mode === "photo" ? (
                <button
                  type="button"
                  disabled={!streamReady}
                  onClick={capturePhoto}
                  aria-label="Take photo"
                  style={{ width: 58, height: 58, borderRadius: "50%", border: "4px solid #fff", background: streamReady ? "#00a884" : "#374248", cursor: streamReady ? "pointer" : "not-allowed", display: "flex", alignItems: "center", justifyContent: "center" }}
                >
                  <Camera size={22} color="#fff" />
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!streamReady}
                  onClick={toggleRecordVideo}
                  aria-label={recording ? "Stop recording" : "Start recording"}
                  style={{ width: 58, height: 58, borderRadius: "50%", border: "4px solid #fff", background: recording ? "#ef4444" : "#e11d48", cursor: streamReady ? "pointer" : "not-allowed", display: "flex", alignItems: "center", justifyContent: "center" }}
                >
                  {recording ? <Square size={20} color="#fff" fill="#fff" /> : <Video size={22} color="#fff" />}
                </button>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
