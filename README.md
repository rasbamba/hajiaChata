# HajiaChat
Private, invitation-only, one-to-one family messaging with WebRTC voice/video calls. Python FastAPI, SQLite, vanilla JavaScript, WebSocket, MediaRecorder and optional coturn. No paid messaging or calling API. Internet/server costs still apply.

## Windows local setup
Open PowerShell in this folder:
```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:INVITE_CODE = "choose-a-long-private-family-code"
$env:APP_ORIGIN = "http://localhost:8000"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```
Open http://localhost:8000. Create two accounts with the same invitation code, in different browsers or browser profiles. Add the exact username of the other account, accept the request, then chat or call. Allow camera/microphone permissions. Localhost is a secure-context exception; other devices need HTTPS.

## Linux
```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
export INVITE_CODE='choose-a-long-private-family-code'
export APP_ORIGIN='http://localhost:8000'
uvicorn main:app --host 127.0.0.1 --port 8000 --workers 1
```
The `.env.example` documents variables; the app does not load it automatically. Set variables in the shell or hosting dashboard.

## Deploy (GitHub + Render)
Push the project files, including render.yaml, to a private GitHub repository. Do not commit .env or data. Create a Render Blueprint from the repository. Review current plan and persistent disk costs before provisioning. Set APP_ORIGIN to the exact HTTPS URL (no trailing slash), SECURE_COOKIE=1, and share the generated INVITE_CODE privately. Set TURN_URL and TURN_SECRET for a TURN server you control; leave empty if testing STUN only. The disk preserves SQLite and uploads. Use exactly one application worker and instance because signaling and presence are process-local. A VPS with Docker and HTTPS reverse proxy is an alternative. Ensure the mounted data directory is writable by the container user; configure ownership if required. Back up the database using SQLite's backup API and back up media separately.

## Reliable calling with coturn
Deploy coturn on a public VPS with a DNS name and valid TLS certificate. Set `fingerprint`, `use-auth-secret`, `static-auth-secret=<long random secret>`, `realm=turn.example.com`, `listening-port=3478`, `tls-listening-port=5349`, `min-port=49160`, `max-port=49200`, certificate and key paths. Configure public/external IP if behind NAT. Open UDP/TCP 3478, TCP 5349 and UDP relay range 49160–49200; configure additional TCP relay ports if needed. Set `TURN_URL=turn:turn.example.com:3478,turns:turn.example.com:5349` and `TURN_SECRET` to the same secret on the application server. Do not expose the secret to the client: the API derives one-hour credentials. The default Google STUN server is external; set STUN_URL to your own coturn STUN endpoint if desired. TURN is necessary for many restrictive networks. Test between two real devices on different networks.

## Features and boundaries
- Invitation code, username/password login, scrypt password hashes, HTTP-only sessions, contact requests, text history, realtime updates, typing, media attachments, microphone recordings, one-to-one voice/video calls with mute/camera controls, mobile layout and installable PWA manifest.
- Calls are app-to-app only; no PSTN, no per-minute telecom charge. Both users must have the app open and connected. No native background incoming calls or push notification service yet.
- WebRTC encrypts media in transit. Messages and attachments are stored on the server and are NOT end-to-end encrypted. Do not advertise WhatsApp-equivalent privacy. HTTPS is required in production.
- 30 MB per media file, 2 minute voice recording, recent 100 messages with pagination. Browser codec support varies. Upload type checks use declared MIME, not full file inspection; add malware scanning, storage quotas, proxy request-size limits, retention and abuse controls before public use.
- No group chat, account recovery, read receipts, or multi-instance coordination. Presence is refreshed on contact reload, not continuous.
- Test: `python test_app.py` checks authentication, contact consent, message persistence, media permissions and origin protection. JavaScript syntax checked separately. Real camera/microphone, cross-network calling, Render deployment and PWA installation still need device tests.

## Version 2 upgrade
Replace the existing repository files with this release, retaining your Render environment variables and persistent data directory. Database columns are added automatically. Use Python 3.12.12 and the pinned requirements for the previous telemetry compatibility issue. On Render, clear build cache and deploy. Profile photos (5 MB), display name and about text are editable. Updates (text, image or video, 30 MB) are visible to accepted contacts for 24 hours; expired uploads are not automatically physically deleted. Installation uses the browser PWA prompt or browser menu; on iOS use Safari Share > Add to Home Screen. No offline messaging or background calling is added. Free Render storage remains ephemeral. Browser/device installation and real calls require live testing.
