import { useEffect, useRef, useState } from "react";
import { CalendarClock, FilePlus2, Mic, Pause, Play, Send, Square, Trash2, X } from "lucide-react";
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
  onOpenSchedule,
  upload,
  disabled = false,
}) {
  const [emojiOpen, setEmojiOpen] = useState(false);
  const [pendingFile, setPendingFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [recording, setRecording] = useState(false);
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
  const recordStartRef = useRef(0);
  const holdStartedAtRef = useRef(0);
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
    if (recording || disabled || sendingVoice) return;
    setVoiceError("");
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setVoiceError("Voice recording is not supported in this browser.");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStreamRef.current = stream;
      const mimeType = pickAudioMimeType();
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      mediaRecorderRef.current = recorder;
      chunksRef.current = [];
      cancelOnStopRef.current = false;
      recordStartRef.current = Date.now();
      setRecordSeconds(0);
      setRecording(true);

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

      recorder.onstop = () => {
        cleanupRecordingResources();
        setRecording(false);
        if (cancelOnStopRef.current) {
          chunksRef.current = [];
          return;
        }
        const elapsed = Math.max(0.5, (Date.now() - recordStartRef.current) / 1000);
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
      recordTimerRef.current = setInterval(() => {
        setRecordSeconds(Math.floor((Date.now() - recordStartRef.current) / 1000));
      }, 250);
    } catch {
      cleanupRecordingResources();
      setRecording(false);
      setVoiceError("Microphone permission denied or unavailable.");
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
    }
    if (recordedVoice?.url) URL.revokeObjectURL(recordedVoice.url);
    setRecordedVoice(null);
    setPreviewPlaying(false);
    setVoiceError("");
  };

  const handleMicPointerDown = () => {
    if (recording) {
      stopRecording();
      return;
    }
    holdStartedAtRef.current = Date.now();
    startRecording();
  };

  const handleMicPointerUp = () => {
    if (!recording) return;
    const heldMs = Date.now() - holdStartedAtRef.current;
    if (heldMs > 450) {
      stopRecording();
    }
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
    setSendingVoice(true);
    setVoiceError("");
    try {
      await onSendVoice(recordedVoice.blob, recordedVoice.duration, recordedVoice.filename);
      URL.revokeObjectURL(recordedVoice.url);
      setRecordedVoice(null);
      setPreviewPlaying(false);
    } catch {
      setVoiceError("Failed to send voice message.");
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
      {emojiOpen && <div className="emoji-popover"><EmojiPicker onSelect={appendEmoji} onClose={() => setEmojiOpen(false)} /></div>}
      <div className="composer-shell">
        {replyTo && <div className="composer-context"><span><b>Replying to</b><small>{replyTo.sender?.full_name || replyTo.content || "Message"}</small></span><button type="button" onClick={onClearReply} aria-label="Cancel reply"><X size={15} /></button></div>}
        {editing && <div className="composer-context editing-context"><span><b>Editing message</b><small>Update the message and send to save</small></span><button type="button" onClick={onCancelEdit} aria-label="Cancel editing"><X size={15} /></button></div>}
        {upload && <div className="upload-progress"><span>Sending {upload.name}</span><progress max="100" value={upload.progress} /><b>{upload.progress}%</b></div>}
        {voiceError && <div className="composer-context voice-error-banner"><span><b>Voice message</b><small>{voiceError}</small></span><button type="button" onClick={() => setVoiceError("")} aria-label="Dismiss voice error"><X size={15} /></button></div>}
        {recording ? (
          <div className="composer voice-recording-bar" role="status" aria-live="polite">
            <span className="voice-rec-dot" aria-hidden="true" />
            <span className="voice-rec-timer">{formatVoiceTime(recordSeconds)}</span>
            <div className="voice-rec-waveform" aria-hidden="true">
              {recordLevels.map((lvl, idx) => (
                <span key={idx} style={{ height: `${lvl}%` }} />
              ))}
            </div>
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
            <button type="button" className="send-button" disabled={sendingVoice || connection !== "connected"} onClick={sendVoice} title="Send voice message" aria-label="Send voice message">
              <Send size={17} />
            </button>
          </div>
        ) : (
        <form className="composer" onSubmit={onSend}>
          <input ref={fileRef} type="file" accept={supportedFiles} hidden onChange={(event) => setPendingFile(event.target.files?.[0] || null)} />
          <button type="button" className="composer-tool" disabled={disabled} title="Attach a file" aria-label="Attach a file" onClick={() => fileRef.current?.click()}><FilePlus2 size={19} /></button>
          <button type="button" className="composer-tool emoji-trigger" disabled={disabled} title="Choose emoji" aria-label="Choose emoji" onClick={() => setEmojiOpen((open) => !open)}>☺</button>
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
            placeholder={disabled ? "Messaging unavailable" : "Write a message…"}
            rows={1}
            aria-label="Message"
          />
          <span className="composer-hint">↵ send · ⇧↵ new line</span>
          <button
            type="button"
            className="composer-tool voice-mic-btn"
            disabled={disabled || connection !== "connected"}
            onPointerDown={handleMicPointerDown}
            onPointerUp={handleMicPointerUp}
            title="Hold or click to record a voice message"
            aria-label="Record voice message"
          >
            <Mic size={18} />
          </button>
          <button
            type="button"
            className="composer-tool"
            disabled={disabled || Boolean(editing) || !draft.trim()}
            onClick={() => onOpenSchedule?.()}
            title="Schedule message"
            aria-label="Schedule message"
          >
            <CalendarClock size={18} />
          </button>
          <button className="send-button" type="submit" disabled={disabled || !draft.trim() || connection !== "connected"} title={connection === "connected" ? "Send message" : "Waiting for connection"} aria-label="Send message"><Send size={17} /></button>
        </form>
        )}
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
