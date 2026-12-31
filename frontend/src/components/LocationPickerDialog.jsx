import { useEffect, useState } from "react";
import { MapPin, Navigation, Radio, X } from "lucide-react";

const DURATIONS = [
  { minutes: 15, label: "15 minutes" },
  { minutes: 60, label: "1 hour" },
  { minutes: 480, label: "8 hours" },
];

export default function LocationPickerDialog({ onSend, onClose }) {
  const [mode, setMode] = useState("current"); // current | live
  const [durationMinutes, setDurationMinutes] = useState(60);
  const [label, setLabel] = useState("");
  const [coords, setCoords] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const requestLocation = () => {
    if (!navigator.geolocation) {
      setError("Geolocation is not supported by your browser.");
      return;
    }
    setLoading(true);
    setError("");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({
          latitude: pos.coords.latitude,
          longitude: pos.coords.longitude,
          accuracy: pos.coords.accuracy,
        });
        setLoading(false);
      },
      (err) => {
        setLoading(false);
        if (err.code === err.PERMISSION_DENIED) {
          setError("Location permission denied. Please allow location access in your browser settings to share your location.");
        } else {
          setError("Could not retrieve your location. Please try again.");
        }
      },
      { enableHighAccuracy: true, timeout: 15000 }
    );
  };

  useEffect(() => {
    requestLocation();
  }, []);

  const handleConfirm = (e) => {
    e.preventDefault();
    if (!coords) return;
    onSend?.({
      ...coords,
      is_live: mode === "live",
      duration_minutes: mode === "live" ? durationMinutes : null,
      label: label.trim() || (mode === "live" ? "Live location" : "Current location"),
    });
  };

  const mapUrl = coords
    ? `https://www.openstreetmap.org/export/embed.html?bbox=${coords.longitude - 0.008},${coords.latitude - 0.006},${coords.longitude + 0.008},${coords.latitude + 0.006}&layer=mapnik&marker=${coords.latitude},${coords.longitude}`
    : "";

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal" role="dialog" aria-modal="true" aria-labelledby="loc-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">OPT-IN LOCATION SHARING</span>
            <h2 id="loc-title"><MapPin size={18} style={{ verticalAlign: "middle", marginRight: 6 }} />Share Location</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close location picker"><X size={18} /></button>
        </header>
        <form onSubmit={handleConfirm} className="disappearing-form">
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" className={`secondary-button ${mode === "current" ? "active" : ""}`} style={{ flex: 1 }} onClick={() => setMode("current")}>
              <Navigation size={14} /> Current location
            </button>
            <button type="button" className={`secondary-button ${mode === "live" ? "active" : ""}`} style={{ flex: 1 }} onClick={() => setMode("live")}>
              <Radio size={14} /> Live location
            </button>
          </div>

          {mode === "live" && (
            <label className="privacy-row">
              <span>Sharing duration</span>
              <select value={durationMinutes} onChange={(e) => setDurationMinutes(Number(e.target.value))}>
                {DURATIONS.map((d) => <option key={d.minutes} value={d.minutes}>{d.label}</option>)}
              </select>
            </label>
          )}

          {loading && <p className="quiet-empty">Requesting your location…</p>}
          {error && (
            <div className="form-error" role="alert">
              <p>{error}</p>
              <button type="button" className="secondary-button" onClick={requestLocation}>Try again</button>
            </div>
          )}

          {coords && (
            <>
              <div style={{ borderRadius: 12, overflow: "hidden", border: "1px solid rgba(148,163,184,0.25)", height: 210 }}>
                <iframe title="Location preview map" src={mapUrl} style={{ width: "100%", height: "100%", border: 0 }} loading="lazy" />
              </div>
              <small style={{ opacity: 0.75 }}>
                Lat: {coords.latitude.toFixed(5)}, Lng: {coords.longitude.toFixed(5)}
                {coords.accuracy ? ` (±${Math.round(coords.accuracy)} m)` : ""}
              </small>
            </>
          )}

          <label className="privacy-row">
            <span>Label (optional)</span>
            <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="e.g. Office, Home" maxLength={200} />
          </label>

          <footer>
            <button type="button" className="secondary-button" onClick={onClose}>Cancel</button>
            <button type="submit" className="primary-button" disabled={!coords || loading}>
              {mode === "live" ? "Start sharing live" : "Send location"}
            </button>
          </footer>
        </form>
      </section>
    </div>
  );
}
