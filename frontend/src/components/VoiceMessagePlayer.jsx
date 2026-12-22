import { useEffect, useMemo, useRef, useState } from "react";
import { Mic, Pause, Play } from "lucide-react";
import api from "../api";

const SPEEDS = [1, 1.5, 2];
const BAR_COUNT = 26;

function formatDuration(seconds) {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function buildWaveformBars(seedString = "") {
  let seed = 7;
  for (let i = 0; i < seedString.length; i += 1) {
    seed = (seed * 31 + seedString.charCodeAt(i)) % 997;
  }
  return Array.from({ length: BAR_COUNT }, (_, idx) => {
    const val = Math.abs(Math.sin((idx + 1) * 0.65 + seed * 0.1) * 0.6 + Math.cos((idx + 2) * 0.35 + seed) * 0.4);
    return Math.max(22, Math.min(96, Math.round(24 + val * 72)));
  });
}

export default function VoiceMessagePlayer({ attachment, outgoing = false }) {
  const [url, setUrl] = useState("");
  const [loadError, setLoadError] = useState("");
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(attachment?.duration_seconds || 0);
  const [speedIndex, setSpeedIndex] = useState(0);
  const audioRef = useRef(null);

  const bars = useMemo(() => buildWaveformBars(attachment?.id || attachment?.original_filename || "voice"), [attachment?.id, attachment?.original_filename]);

  useEffect(() => {
    let active = true;
    let objectUrl;
    if (!attachment?.id) return undefined;
    setUrl("");
    setLoadError("");
    api.get(`/attachments/${attachment.id}/download`, { responseType: "blob" })
      .then(({ data }) => {
        objectUrl = URL.createObjectURL(data);
        if (active) setUrl(objectUrl);
        else URL.revokeObjectURL(objectUrl);
      })
      .catch(() => {
        if (active) setLoadError("Voice message unavailable");
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [attachment?.id]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.playbackRate = SPEEDS[speedIndex];
  }, [speedIndex, url]);

  const togglePlay = async () => {
    const audio = audioRef.current;
    if (!audio || !url) return;
    if (playing) {
      audio.pause();
      setPlaying(false);
    } else {
      try {
        await audio.play();
        setPlaying(true);
      } catch {
        setLoadError("Unable to play audio");
      }
    }
  };

  const handleSeek = (event) => {
    const audio = audioRef.current;
    if (!audio || !duration) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    audio.currentTime = ratio * duration;
    setCurrentTime(audio.currentTime);
  };

  const handleSeekKeyDown = (event) => {
    const audio = audioRef.current;
    if (!audio || !duration) return;
    let nextTime;
    if (event.key === "ArrowLeft") nextTime = Math.max(0, audio.currentTime - 5);
    else if (event.key === "ArrowRight") nextTime = Math.min(duration, audio.currentTime + 5);
    else if (event.key === "Home") nextTime = 0;
    else if (event.key === "End") nextTime = duration;
    else return;
    event.preventDefault();
    audio.currentTime = nextTime;
    setCurrentTime(nextTime);
  };

  const cycleSpeed = () => {
    setSpeedIndex((prev) => (prev + 1) % SPEEDS.length);
  };

  if (!attachment) return <p className="attachment-error">Voice message unavailable</p>;
  if (loadError) return <p className="attachment-error">{loadError}</p>;

  const progress = duration > 0 ? Math.min(1, currentTime / duration) : 0;
  const activeBars = Math.round(progress * BAR_COUNT);

  return (
    <div className={`voice-player ${outgoing ? "outgoing" : "incoming"} ${playing ? "is-playing" : ""}`}>
      {url && (
        <audio
          ref={audioRef}
          src={url}
          preload="metadata"
          onLoadedMetadata={(e) => {
            const d = e.currentTarget.duration;
            if (Number.isFinite(d) && d > 0) setDuration(d);
          }}
          onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onError={() => {
            setPlaying(false);
            setLoadError("Unable to load this voice message");
          }}
          onEnded={() => {
            setPlaying(false);
            setCurrentTime(0);
          }}
        />
      )}
      <button
        type="button"
        className="voice-play-btn"
        onClick={togglePlay}
        disabled={!url}
        aria-label={playing ? "Pause voice message" : "Play voice message"}
      >
        {playing ? <Pause size={16} /> : <Play size={16} />}
      </button>
      <div className="voice-body">
        <div
          className="voice-waveform"
          role="slider"
          aria-label="Voice message progress"
          aria-valuemin={0}
          aria-valuemax={Math.round(duration)}
          aria-valuenow={Math.round(currentTime)}
          tabIndex={0}
          onClick={handleSeek}
          onKeyDown={handleSeekKeyDown}
        >
          {bars.map((height, idx) => (
            <span
              key={idx}
              className={`voice-bar ${idx < activeBars ? "active" : ""}`}
              style={{
                height: `${height}%`,
                animationDelay: `${(idx % 6) * 90}ms`,
              }}
            />
          ))}
        </div>
        <div className="voice-meta">
          <span className="voice-duration">
            <Mic size={11} />
            {playing || currentTime > 0 ? `${formatDuration(currentTime)} / ${formatDuration(duration)}` : formatDuration(duration)}
          </span>
          <button
            type="button"
            className="voice-speed-btn"
            onClick={cycleSpeed}
            aria-label={`Playback speed ${SPEEDS[speedIndex]}x`}
            title="Change playback speed"
          >
            {SPEEDS[speedIndex]}x
          </button>
        </div>
      </div>
    </div>
  );
}
