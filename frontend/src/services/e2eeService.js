/**
 * Client-side WebCrypto E2EE helper (ECDH P-256 key agreement + AES-256-GCM).
 * Private keys are stored strictly in browser IndexedDB and NEVER transmitted to the backend.
 */
import api from "../api";

const DB_NAME = "lan_messenger_e2ee";
const STORE_NAME = "device_keys";
const DEVICE_ID_KEY = "lan_device_id";
const E2EE_PREFIX = "e2ee:v1:";

function openKeyStore() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      if (!req.result.objectStoreNames.contains(STORE_NAME)) {
        req.result.createObjectStore(STORE_NAME);
      }
    };
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function idbGet(key) {
  const db = await openKeyStore();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readonly");
    const req = tx.objectStore(STORE_NAME).get(key);
    req.onsuccess = () => resolve(req.result || null);
    req.onerror = () => reject(req.error);
  });
}

async function idbSet(key, value) {
  const db = await openKeyStore();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, "readwrite");
    const req = tx.objectStore(STORE_NAME).put(value, key);
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error);
  });
}

export function getOrCreateDeviceId() {
  let id = localStorage.getItem(DEVICE_ID_KEY);
  if (!id) {
    id = `dev_${crypto.randomUUID().replace(/-/g, "").slice(0, 16)}`;
    localStorage.setItem(DEVICE_ID_KEY, id);
  }
  return id;
}

export function isEncryptedPayload(text) {
  return typeof text === "string" && text.startsWith(E2EE_PREFIX);
}

export async function ensureDeviceKeyPair() {
  if (!window.crypto?.subtle || !window.indexedDB) return null;
  const deviceId = getOrCreateDeviceId();
  let pair = await idbGet(`keypair:${deviceId}`);
  if (!pair) {
    pair = await crypto.subtle.generateKey(
      { name: "ECDH", namedCurve: "P-256" },
      false, // non-extractable private key
      ["deriveKey"]
    );
    await idbSet(`keypair:${deviceId}`, pair);
  }
  const publicJwk = await crypto.subtle.exportKey("jwk", pair.publicKey);
  const { data } = await api.put("/e2ee/keys", {
    device_id: deviceId,
    public_key_jwk: { kty: publicJwk.kty, crv: publicJwk.crv, x: publicJwk.x, y: publicJwk.y },
  });
  return { deviceId, privateKey: pair.privateKey, publicKey: pair.publicKey, fingerprint: data.fingerprint };
}

export async function deriveSharedAesKey(privateKey, peerPublicJwk) {
  const peerKey = await crypto.subtle.importKey(
    "jwk",
    peerPublicJwk,
    { name: "ECDH", namedCurve: "P-256" },
    false,
    []
  );
  return crypto.subtle.deriveKey(
    { name: "ECDH", public: peerKey },
    privateKey,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"]
  );
}

export async function encryptText(aesKey, plaintext) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const encoded = new TextEncoder().encode(plaintext);
  const cipher = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, aesKey, encoded);
  const ivB64 = btoa(String.fromCharCode(...iv));
  const ctB64 = btoa(String.fromCharCode(...new Uint8Array(cipher)));
  return `${E2EE_PREFIX}${ivB64}.${ctB64}`;
}

export async function decryptText(aesKey, payload) {
  if (!isEncryptedPayload(payload)) return payload;
  const body = payload.slice(E2EE_PREFIX.length);
  const [ivB64, ctB64] = body.split(".");
  if (!ivB64 || !ctB64) return "[Invalid encrypted message]";
  const iv = Uint8Array.from(atob(ivB64), (c) => c.charCodeAt(0));
  const ct = Uint8Array.from(atob(ctB64), (c) => c.charCodeAt(0));
  const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, aesKey, ct);
  return new TextDecoder().decode(plain);
}
