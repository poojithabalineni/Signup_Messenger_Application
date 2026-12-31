# Local HTTPS Setup for iPhone Safari (mkcert + Docker Nginx)

iPhone Safari blocks `navigator.mediaDevices.getUserMedia()` on plain HTTP over a local IP (`http://<MACBOOK_IP>:5173`). Serving the frontend over HTTPS on port `5443` enables microphone, camera, and WSS signaling cleanly.

## 1. Install `mkcert` on macOS
```bash
brew install mkcert
mkcert -install
```

## 2. Find your MacBook's LAN IP
```bash
ipconfig getifaddr en0
```
*(If empty, try `ipconfig getifaddr en1`.)*

## 3. Generate certificates into `./certs/`
Replace `<MACBOOK_IP>` with your actual IP (e.g. `192.168.1.42`):
```bash
mkdir -p certs
mkcert -cert-file certs/cert.pem -key-file certs/key.pem <MACBOOK_IP> localhost 127.0.0.1
```
These files are ignored by Git via `.gitignore` (`certs/`, `*.pem`, `*.key`, `*.crt`).

## 4. Update `CORS_ORIGINS` in `.env`
Add your HTTPS origins to `CORS_ORIGINS`:
```env
CORS_ORIGINS=http://localhost:5173,https://localhost:5443,https://<MACBOOK_IP>:5443
WEB_HTTPS_PORT=5443
```

## 5. Trust the `mkcert` Root CA on your iPhone
1. Find the root CA file:
   ```bash
   mkcert -CAROOT
   ```
   Copy `rootCA.pem` from that folder to your iPhone (AirDrop, email, or iCloud Drive).
2. On iPhone, tap `rootCA.pem` to install the profile.
3. Go to **Settings → General → VPN & Device Management** → select the **mkcert** profile → **Install**.
4. Go to **Settings → General → About → Certificate Trust Settings** → turn **ON** full trust for **mkcert**.

## 6. Rebuild and restart Docker containers
```bash
docker compose up -d --build frontend
docker compose restart backend
```
*(Run `docker compose up -d --build frontend` after creating `./certs/cert.pem` and `./certs/key.pem` — Nginx requires both files on startup.)*

## 7. Test URLs
- **MacBook (HTTPS):** `https://localhost:5443`
- **MacBook (HTTP fallback):** `http://localhost:5173`
- **iPhone Safari (HTTPS):** `https://<MACBOOK_IP>:5443`
- **Backend Health (via Nginx HTTPS proxy):** `https://<MACBOOK_IP>:5443/api/health`
