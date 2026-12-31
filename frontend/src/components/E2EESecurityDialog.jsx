import { useEffect, useState } from "react";
import { ShieldCheck, X } from "lucide-react";
import api from "../api";
import { ensureDeviceKeyPair } from "../services/e2eeService";

/**
 * Encryption & Device Verification modal showing ECDH P-256 public key fingerprints
 * and clear status on E2EE coverage vs historical unencrypted messages.
 */
export default function E2EESecurityDialog({ peer, onClose }) {
  const [myFingerprint, setMyFingerprint] = useState("");
  const [peerDevices, setPeerDevices] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const mine = await ensureDeviceKeyPair();
        if (active && mine?.fingerprint) setMyFingerprint(mine.fingerprint);
        if (peer?.id) {
          const { data } = await api.get(`/e2ee/keys/${peer.id}`);
          if (active) setPeerDevices(data.devices || []);
        }
      } catch {
        if (active) setError("Could not load device encryption keys.");
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    return () => { active = false; };
  }, [peer?.id]);

  return (
    <div className="modal-backdrop" role="presentation" onClick={onClose}>
      <section className="group-modal pinned-modal" role="dialog" aria-modal="true" aria-labelledby="e2ee-title" onClick={(e) => e.stopPropagation()}>
        <header>
          <div>
            <span className="eyebrow">SECURITY &amp; ENCRYPTION</span>
            <h2 id="e2ee-title"><ShieldCheck size={18} style={{ verticalAlign: "middle", marginRight: 6, color: "#00a884" }} />Device Security Code</h2>
          </div>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Close security info"><X size={18} /></button>
        </header>

        {error && <p className="form-error" role="alert">{error}</p>}
        {loading ? (
          <p className="quiet-empty">Loading public device fingerprints…</p>
        ) : (
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div style={{ padding: 12, borderRadius: 12, background: "rgba(0,168,132,0.1)", border: "1px solid rgba(0,168,132,0.28)" }}>
              <small style={{ opacity: 0.78 }}>Your device fingerprint (ECDH P-256 · private key stays in IndexedDB)</small>
              <div style={{ fontFamily: "ui-monospace, monospace", fontSize: 13, marginTop: 6, letterSpacing: "0.06em" }}>
                {myFingerprint || "WebCrypto unavailable (requires HTTPS)"}
              </div>
            </div>

            {peer && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <div className="list-label">{(peer.full_name || peer.username || "PEER").toUpperCase()}&apos;S REGISTERED DEVICES</div>
                {peerDevices.length === 0 ? (
                  <small style={{ opacity: 0.75 }}>This contact has not registered a device encryption key yet.</small>
                ) : peerDevices.map((d) => (
                  <div key={d.device_id} className="pinned-item">
                    <div className="pinned-item-body">
                      <strong>{d.device_id}</strong>
                      <small style={{ fontFamily: "ui-monospace, monospace" }}>{d.fingerprint}</small>
                    </div>
                  </div>
                ))}
              </div>
            )}

            <small style={{ opacity: 0.75, lineHeight: 1.45 }}>
              Private keys never leave your device. Historical unencrypted messages remain readable and are not retroactively re-encrypted. Full Signal Double Ratchet / Sender Keys automatic message &amp; media encryption requires audited Signal library integration.
            </small>
          </div>
        )}
      </section>
    </div>
  );
}
