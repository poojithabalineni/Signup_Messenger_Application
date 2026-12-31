import { useEffect, useRef, useState } from "react";
import { CalendarClock, Camera, FilePlus2, Image, Lock, MapPin, Mic, Pause, Play, Plus, Send, Smile, Square, Trash2, X } from "lucide-react";
import StickerPicker from "./StickerPicker";
import CameraCaptureDialog from "./CameraCaptureDialog";
import Avatar from "./Avatar";
import EmojiPicker from "./EmojiPicker";

function formatVoiceTime(seconds = 0) {
  const total = Math.max(0, Math.round(seconds));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function pickAudioMimeType() {
  if (typeof MediaRecorder === "undefined") return "";
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"];
  return candidates.find((type) => MediaRecorder.isTypeSupported?.(type)) || "";
}

function extensionForMime(mimeType = "") {
  if (mimeType.includes("ogg")) return ".ogg";
  if (mimeType.includes("mp4")) return ".m4a";
  return ".webm";
}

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
  onSendVoice,
  onSendSticker,
  onOpenSchedule,
  onOpenLocation,
  permissions,
  onPermissionsChange,
  onCancelUpload,
  upload,
  disabled = false,
}) {
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [pickerTab, setPickerTab] = useState("emoji"); // emoji | stickers
  const [permOpen, setPermOpen] = useState(false);
  const [policyMode, setPolicyMode] = useState("standard");
  const [attachMenuOpen, setAttachMenuOpen] = useState(false);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [pendingFile, setPendingFile] = useState(null);
  const mediaFileRef = useRef(null);
  const attachWrapRef = useRef(null);
  const hasText = Boolean(draft.trim());

  useEffect(() => {
    if (!attachMenuOpen) return undefined;
    const onOutside = (e) => {
      if (attachWrapRef.current && !attachWrapRef.current.contains(e.target)) {
        setAttachMenuOpen(false);
      }
    };
    document.addEventListener("pointerdown", onOutside);
    return () => document.removeEventListener("pointerdown", onOutside);
  }, [attachMenuOpen]);
  const [previewUrl, setPreviewUrl] = useState("");
  const [recording, setRecording] = useState(false);
  const [recordingPaused, setRecordingPaused] = useState(false);
  const [startingRecording, setStartingRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [recordLevels, setRecordLevels] = useState(() => Array(18).fill(28));
  const [recordedVoice, setRecordedVoice] = useState(null); // { blob, url, duration, filename }
  const [previewPlaying, setPreviewPlaying] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const [sendingVoice, setSendingVoice] = useState(false);
  const fileRef = useRef(null);
  const textRef = useRef(null);
  const mediaRecorderRef = useRef(null);
  const mediaStreamRef = useRef(null);
  const chunksRef = useRef([]);
  const recordTimerRef = useRef(null);
  const elapsedRecordingRef = useRef(0);
  const recordingSegmentStartedRef = useRef(0);
  const cancelOnStopRef = useRef(false);
  const audioContextRef = useRef(null);
  const animFrameRef = useRef(null);
  const previewAudioRef = useRef(null);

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

  useEffect(() => {
    return () => {
      clearInterval(recordTimerRef.current);
      cancelAnimationFrame(animFrameRef.current);
      if (mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      }
      if (audioContextRef.current) {
        audioContextRef.current.close().catch(() => {});
      }
      if (recordedVoice?.url) {
        URL.revokeObjectURL(recordedVoice.url);
      }
    };
  }, [recordedVoice?.url]);

  const cleanupRecordingResources = () => {
    clearInterval(recordTimerRef.current);
    cancelAnimationFrame(animFrameRef.current);
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((track) => track.stop());
      mediaStreamRef.current = null;
    }
    if (audioContextRef.current) {
      audioContextRef.current.close().catch(() => {});
      audioContextRef.current = null;
    }
  };

  const startRecording = async () => {
    if (recording || startingRecording || disabled || sendingVoice) return;
    setVoiceError("");
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setVoiceError("Voice recording is not supported in this browser.");
      return;
    }
    setStartingRecording(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
      const mimeType = pickAudioMimeType();
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      chunksRef.current = [];
      cancelOnStopRef.current = false;
      elapsedRecordingRef.current = 0;
      recordingSegmentStartedRef.current = 0;
      setRecordSeconds(0);
      setRecording(true);
      setRecordingPaused(false);

      // Live waveform via Web Audio API
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        const ctx = new AudioCtx();
        audioContextRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 64;
        source.connect(analyser);
        const dataArray = new Uint8Array(analyser.frequencyBinCount);
        const tick = () => {
          analyser.getByteFrequencyData(dataArray);
          const next = Array.from({ length: 18 }, (_, i) => {
            const val = dataArray[i % dataArray.length] || 0;
            return Math.max(18, Math.min(100, Math.round((val / 255) * 100)));
          });
          setRecordLevels(next);
          animFrameRef.current = requestAnimationFrame(tick);
        };
        tick();
      } catch {
        // Fallback: CSS animation handles bars
      }

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data);
        }
      };
      recorder.onpause = () => {
        if (recordingSegmentStartedRef.current) {
          elapsedRecordingRef.current += (Date.now() - recordingSegmentStartedRef.current) / 1000;
          recordingSegmentStartedRef.current = 0;
        }
        setRecordingPaused(true);
      };
      recorder.onresume = () => {
        recordingSegmentStartedRef.current = Date.now();
        setRecordingPaused(false);
      };

      recorder.onstop = () => {
        if (recordingSegmentStartedRef.current) {
          elapsedRecordingRef.current += (Date.now() - recordingSegmentStartedRef.current) / 1000;
          recordingSegmentStartedRef.current = 0;
        }
        cleanupRecordingResources();
        setRecording(false);
        setRecordingPaused(false);
        clearInterval(recordTimerRef.current);
        if (cancelOnStopRef.current) {
          chunksRef.current = [];
          elapsedRecordingRef.current = 0;
          return;
        }
        const elapsed = Math.max(0.5, elapsedRecordingRef.current);
        const finalMime = recorder.mimeType || mimeType || "audio/webm";
        const blob = new Blob(chunksRef.current, { type: finalMime });
        chunksRef.current = [];
        if (blob.size === 0) {
          setVoiceError("No audio was captured. Please try again.");
          return;
        }
        const url = URL.createObjectURL(blob);
        const filename = `voice-message-${Date.now()}${extensionForMime(finalMime)}`;
        setRecordedVoice({ blob, url, duration: elapsed, filename });
      };

      recorder.start(200);
      recordingSegmentStartedRef.current = Date.now();
      recordTimerRef.current = setInterval(() => {
        const activeSegment = recordingSegmentStartedRef.current
          ? (Date.now() - recordingSegmentStartedRef.current) / 1000
          : 0;
        setRecordSeconds(Math.floor(elapsedRecordingRef.current + activeSegment));
      }, 250);
    } catch (error) {
      cleanupRecordingResources();
      setRecording(false);
      const errorName = error instanceof Error ? error.name : "";
      setVoiceError(
        errorName === "NotAllowedError" || errorName === "SecurityError"
          ? "Microphone permission was denied. Allow microphone access and try again."
          : errorName === "NotFoundError"
            ? "No microphone was found."
            : "Unable to start microphone recording. Please try again."
      );
    } finally {
      setStartingRecording(false);
    }
  };

  const toggleRecordingPause = () => {
    const recorder = mediaRecorderRef.current;
    if (!recorder) return;
    if (recorder.state === "recording") {
      recorder.pause();
    } else if (recorder.state === "paused") {
      recorder.resume();
    }
  };

  const stopRecording = () => {
    if (!recording || !mediaRecorderRef.current) return;
    if (mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    }
  };

  const cancelRecording = () => {
    cancelOnStopRef.current = true;
    if (recording && mediaRecorderRef.current && mediaRecorderRef.current.state !== "inactive") {
      mediaRecorderRef.current.stop();
    } else {
      cleanupRecordingResources();
      setRecording(false);
      setRecordingPaused(false);
    }
    elapsedRecordingRef.current = 0;
    recordingSegmentStartedRef.current = 0;
    setRecordSeconds(0);
    if (recordedVoice?.url) URL.revokeObjectURL(recordedVoice.url);
    setRecordedVoice(null);
    setPreviewPlaying(false);
    setVoiceError("");
  };

  const togglePreviewPlay = async () => {
    const audio = previewAudioRef.current;
    if (!audio) return;
    if (previewPlaying) {
      audio.pause();
      setPreviewPlaying(false);
    } else {
      try {
        await audio.play();
        setPreviewPlaying(true);
      } catch {
        setVoiceError("Unable to play preview.");
      }
    }
  };

  const sendVoice = async () => {
    if (!recordedVoice || !onSendVoice || sendingVoice) return;
    if (!recordedVoice.blob || recordedVoice.blob.size === 0) {
      setVoiceError("Cannot send an empty voice recording.");
      return;
    }
    setSendingVoice(true);
    setVoiceError("");
    try {
      await onSendVoice(recordedVoice.blob, recordedVoice.duration, recordedVoice.filename);
      URL.revokeObjectURL(recordedVoice.url);
      setRecordedVoice(null);
      setPreviewPlaying(false);
    } catch (err) {
      const msg = err?.response?.data?.detail?.message || "Failed to send voice message. Please try again.";
      setVoiceError(msg);
    } finally {
      setSendingVoice(false);
    }
  };

  const closeFilePreview = () => {
    if (upload) return;
    setPendingFile(null);
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <>
      {emojiOpen && (
        <div className="wa-combined-picker" role="dialog" aria-label="Emoji and Stickers">
          <div className="wa-combined-picker-tabs">
            <button type="button" className={`filter-tab ${pickerTab === "emoji" ? "active" : ""}`} onClick={() => setPickerTab("emoji")}>Emoji</button>
            <button type="button" className={`filter-tab ${pickerTab === "stickers" ? "active" : ""}`} onClick={() => setPickerTab("stickers")}>Stickers</button>
            <button type="button" className="icon-button" onClick={() => setEmojiOpen(false)} aria-label="Close picker" style={{ marginLeft: "auto", width: 26, height: 26 }}><X size={15} /></button>
          </div>
          {pickerTab === "emoji" ? (
            <EmojiPicker onSelect={appendEmoji} onClose={() => setEmojiOpen(false)} />
          ) : (
            <StickerPicker
              onClose={() => setEmojiOpen(false)}
              onSelect={(stickerToken) => {
                if (onSendSticker) onSendSticker(stickerToken);
                else onDraftChange?.(stickerToken);
                setEmojiOpen(false);
              }}
            />
          )}
        </div>
      )}
      <div className="composer-shell">
        {replyTo && <div className="composer-context"><span><b>Replying to</b><small>{replyTo.sender?.full_name || replyTo.content || "Message"}</small></span><button type="button" onClick={onClearReply} aria-label="Cancel reply"><X size={15} /></button></div>}
        {editing && <div className="composer-context editing-context"><span><b>Editing message</b><small>Update the message and send to save</small></span><button type="button" onClick={onCancelEdit} aria-label="Cancel editing"><X size={15} /></button></div>}
        {upload && (
          <div className="upload-progress">
            <span>Sending {upload.name}</span>
            <progress max="100" value={upload.progress} />
            <b>{upload.progress}%</b>
            {onCancelUpload && (
              <button type="button" onClick={onCancelUpload} aria-label="Cancel upload" title="Cancel upload">
                <X size={14} />
              </button>
            )}
          </div>
        )}
        {voiceError && <div className="composer-context voice-error-banner"><span><b>Voice message</b><small>{voiceError}</small></span><button type="button" onClick={() => setVoiceError("")} aria-label="Dismiss voice error"><X size={15} /></button></div>}
        {permOpen && permissions && (
          <div className="composer-context permissions-popover policy-preset-popover" role="region" aria-label="Attachment access">
            <div className="policy-preset-header">
              <span><Lock size={13} style={{ display: "inline", verticalAlign: "-2px", marginRight: 5 }} />Attachment access</span>
              <button type="button" onClick={() => setPermOpen(false)} aria-label="Close attachment access"><X size={15} /></button>
            </div>
            <div className="policy-preset-grid">
              <button
                type="button"
                className={`policy-preset-btn ${policyMode === "standard" ? "active" : ""}`}
                onClick={() => {
                  setPolicyMode("standard");
                  onPermissionsChange?.({ allow_forward: true, allow_save: true, allow_download: true });
                }}
              >
                Standard sharing
              </button>
              <button
                type="button"
                className={`policy-preset-btn ${policyMode === "in_app" ? "active" : ""}`}
                onClick={() => {
                  setPolicyMode("in_app");
                  onPermissionsChange?.({ allow_forward: false, allow_save: false, allow_download: false });
                }}
              >
                In-app only
              </button>
              <button
                type="button"
                className={`policy-preset-btn ${policyMode === "view_only" ? "active" : ""}`}
                onClick={() => {
                  setPolicyMode("view_only");
                  onPermissionsChange?.({ allow_forward: false, allow_save: false, allow_download: false });
                }}
              >
                View only
              </button>
              <button
                type="button"
                className={`policy-preset-btn ${policyMode === "custom" ? "active" : ""}`}
                onClick={() => {
                  setPolicyMode("custom");
                  onPermissionsChange?.({ allow_forward: false, allow_save: true, allow_download: false });
                }}
              >
                Custom access
              </button>
            </div>
            {policyMode === "custom" && (
              <div className="policy-custom-checks">
                <label><input type="checkbox" checked={permissions.allow_forward} onChange={(e) => onPermissionsChange?.({ ...permissions, allow_forward: e.target.checked })} /> In-app forward</label>
                <label><input type="checkbox" checked={permissions.allow_save} onChange={(e) => onPermissionsChange?.({ ...permissions, allow_save: e.target.checked })} /> Save to vault</label>
                <label><input type="checkbox" checked={permissions.allow_download} onChange={(e) => onPermissionsChange?.({ ...permissions, allow_download: e.target.checked })} /> Download to device</label>
              </div>
            )}
            <small className="policy-note">
              {policyMode === "standard"
                ? "Recipients can forward in-app, save to their vault, and download the file to their device."
                : policyMode === "in_app"
                  ? "Normal in-app viewing and playback allowed via /preview. Forwarding, vault saving, and device download are blocked."
                  : policyMode === "view_only"
                    ? "Read-only inline preview only. No download, vault save, or forwarding controls provided (screenshots cannot be prevented)."
                    : "Custom rules apply inside Ocnora Connect. If device download is enabled, recipients can still share the downloaded file externally."}
            </small>
          </div>
        )}
        {recording ? (
          <div className={`composer voice-recording-bar${recordingPaused ? " is-paused" : ""}`} role="status" aria-live="polite">
            <span className="voice-rec-dot" aria-hidden="true" />
            <span className="voice-rec-timer">
              {formatVoiceTime(recordSeconds)}
              {recordingPaused && <small className="voice-rec-paused-label">Paused</small>}
            </span>
            <div className="voice-rec-waveform" aria-hidden="true">
              {recordLevels.map((lvl, idx) => (
                <span key={idx} style={{ height: `${lvl}%` }} />
              ))}
            </div>
            <button type="button" className="composer-tool" onClick={toggleRecordingPause} title={recordingPaused ? "Resume recording" : "Pause recording"} aria-label={recordingPaused ? "Resume recording" : "Pause recording"}>
              {recordingPaused ? <Play size={18} /> : <Pause size={18} />}
            </button>
            <button type="button" className="composer-tool" onClick={cancelRecording} title="Cancel recording" aria-label="Cancel recording">
              <Trash2 size={18} />
            </button>
            <button type="button" className="send-button" onClick={stopRecording} title="Stop recording" aria-label="Stop recording">
              <Square size={15} />
            </button>
          </div>
        ) : recordedVoice ? (
          <div className="composer voice-preview-bar">
            <audio
              ref={previewAudioRef}
              src={recordedVoice.url}
              onEnded={() => setPreviewPlaying(false)}
            />
            <button type="button" className="composer-tool" onClick={togglePreviewPlay} aria-label={previewPlaying ? "Pause preview" : "Play preview"}>
              {previewPlaying ? <Pause size={18} /> : <Play size={18} />}
            </button>
            <div className="voice-preview-info">
              <strong>Voice recording</strong>
              <small>{formatVoiceTime(recordedVoice.duration)} · Ready to send</small>
            </div>
            <button type="button" className="composer-tool" disabled={sendingVoice} onClick={cancelRecording} title="Discard voice message" aria-label="Discard voice message">
              <Trash2 size={18} />
            </button>
            <button type="button" className="send-button" disabled={sendingVoice || disabled} onClick={sendVoice} title={sendingVoice ? "Sending voice message…" : "Send voice message"} aria-label="Send voice message">
              <Send size={17} />
            </button>
          </div>
        ) : (
        <form className="composer wa-clean-composer" onSubmit={onSend} style={{ position: "relative" }}>
          <input ref={fileRef} type="file" accept={supportedFiles} hidden onChange={(event) => { setPendingFile(event.target.files?.[0] || null); setAttachMenuOpen(false); }} />
          <input ref={mediaFileRef} type="file" accept="image/*,video/*" hidden onChange={(event) => { setPendingFile(event.target.files?.[0] || null); setAttachMenuOpen(false); }} />

          <div ref={attachWrapRef} style={{ position: "relative", flexShrink: 0 }}>
            <button
              type="button"
              className="composer-tool wa-plus-btn"
              disabled={disabled}
              title="Add attachment or action"
              aria-label="Open attachment menu"
              aria-expanded={attachMenuOpen}
              onClick={() => setAttachMenuOpen((o) => !o)}
            >
              <Plus size={21} style={{ transform: attachMenuOpen ? "rotate(45deg)" : "none", transition: "transform 160ms ease" }} />
            </button>
            {attachMenuOpen && (
              <div className="wa-attach-sheet" role="menu" aria-label="Attachment options" onClick={(e) => e.stopPropagation()}>
                <button type="button" role="menuitem" onClick={() => { setAttachMenuOpen(false); fileRef.current?.click(); }}>
                  <span className="wa-attach-icon" style={{ background: "#7c3aed" }}><FilePlus2 size={18} /></span>
                  <span>Documents</span>
                </button>
                <button type="button" role="menuitem" onClick={() => { setAttachMenuOpen(false); mediaFileRef.current?.click(); }}>
                  <span className="wa-attach-icon" style={{ background: "#2563eb" }}><Image size={18} /></span>
                  <span>Photos &amp; Videos</span>
                </button>
                <button type="button" role="menuitem" onClick={() => { setAttachMenuOpen(false); setCameraOpen(true); }}>
                  <span className="wa-attach-icon" style={{ background: "#e11d48" }}><Camera size={18} /></span>
                  <span>Camera</span>
                </button>
                <button type="button" role="menuitem" onClick={() => { setAttachMenuOpen(false); onOpenLocation?.(); }}>
                  <span className="wa-attach-icon" style={{ background: "#00a884" }}><MapPin size={18} /></span>
                  <span>Location</span>
                </button>
                <button type="button" role="menuitem" disabled={Boolean(editing) || !hasText} onClick={() => { setAttachMenuOpen(false); onOpenSchedule?.(); }}>
                  <span className="wa-attach-icon" style={{ background: "#d97706" }}><CalendarClock size={18} /></span>
                  <span>Schedule</span>
                </button>
                <button type="button" role="menuitem" disabled={Boolean(editing)} onClick={() => { setAttachMenuOpen(false); setPermOpen((o) => !o); }}>
                  <span className="wa-attach-icon" style={{ background: "#475569" }}><Lock size={18} /></span>
                  <span>Permissions</span>
                </button>
              </div>
            )}
          </div>

          <div className="wa-input-pill">
            <button
              type="button"
              className="composer-tool wa-emoji-btn"
              disabled={disabled}
              title="Emoji & Stickers"
              aria-label="Open emoji and stickers"
              onClick={() => setEmojiOpen((open) => !open)}
            >
              <Smile size={20} />
            </button>
            <textarea
              ref={textRef}
              value={draft}
              disabled={disabled}
              onChange={(event) => onDraftChange(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder={disabled ? "Messaging unavailable" : "Message"}
              rows={1}
              aria-label="Message"
            />
          </div>

          {!hasText && (
            <button
              type="button"
              className="composer-tool wa-cam-btn"
              disabled={disabled}
              title="Open camera"
              aria-label="Open camera"
              onClick={() => { setAttachMenuOpen(false); setCameraOpen(true); }}
            >
              <Camera size={20} />
            </button>
          )}

          {hasText ? (
            <button
              className="send-button wa-action-circle"
              type="submit"
              disabled={disabled || connection !== "connected"}
              title={connection === "connected" ? "Send message" : "Waiting for connection"}
              aria-label="Send message"
            >
              <Send size={17} />
            </button>
          ) : (
            <button
              type="button"
              className="send-button wa-action-circle voice-mic-btn"
              disabled={disabled || startingRecording || sendingVoice || connection !== "connected"}
              onClick={startRecording}
              title={startingRecording ? "Requesting microphone access" : "Record a voice message"}
              aria-label="Record voice message"
            >
              {startingRecording ? <span className="voice-mic-loading" aria-hidden="true" /> : <Mic size={19} />}
            </button>
          )}
        </form>
        )}
      </div>
      {cameraOpen && (
        <CameraCaptureDialog
          onSendFile={(file) => onUpload(file)}
          onClose={() => setCameraOpen(false)}
          onFallbackUpload={() => mediaFileRef.current?.click()}
        />
      )}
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
