# Deploying Trading ML Studio on Google Cloud (e2-micro Always Free)

End-to-end deploy of the backend (FastAPI + APScheduler + SQLite) to a free
GCP VM. Frontend hosting is a separate step at the end.

## 0. Prerequisites
- A Google Cloud account (free; credit card required as fraud check).
- Your Alpaca **paper** API key + secret (from <https://alpaca.markets>).
- The project source on your laptop.

## 1. Create the VM (Google Cloud Console)
1. **Compute Engine → VM instances → Create instance.**
2. **Name:** `tradingml`
3. **Region:** `us-east1` (South Carolina) — closest to Alpaca, **and** one of
   the three Always-Free regions (`us-west1`, `us-central1`, `us-east1`).
4. **Machine configuration → Series → E2 → Machine type `e2-micro`** (the only
   Always-Free machine type; **stay on E2** or you'll be billed).
5. **Boot disk:** Debian 12 (or Ubuntu 24.04 LTS), **30 GB standard
   persistent disk** (the free quota).
6. **Firewall:** check **Allow HTTP** *and* **Allow HTTPS**.
7. Click **Create**. Wait ~30 s for it to go green.

## 2. Allow port 8000 (one-time)
By default GCP only opens 80/443. We're going to run uvicorn on **8000**.
- **VPC network → Firewall → Create firewall rule.**
- **Name:** `allow-tradingml`
- **Targets:** *All instances in the network*  (or use a network tag — see
  notes at the bottom).
- **Source IPv4 ranges:** `0.0.0.0/0`
- **Protocols and ports:** TCP, ports `8000`.
- **Create.**

## 3. SSH into the VM
Easiest: click the **SSH** button next to your VM in the Compute Engine list.
A browser-based shell opens. You're now `your-name@tradingml:~$`.

## 4. Upload the project
Two paths — pick one.

### A. Direct upload from your laptop (no GitHub needed)
On **your laptop**, in PowerShell:
```powershell
cd "C:\Users\user\Desktop\trading stuff"
# Strip large untracked stuff before uploading
tar --exclude=".git" --exclude="backend/.venv" --exclude="frontend/node_modules" `
    --exclude="frontend/dist" --exclude="backend/data" `
    -czf trading-ml-studio.tar.gz .
gcloud compute scp trading-ml-studio.tar.gz tradingml:~ --zone=us-east1-b
```
Then on the VM:
```bash
mkdir -p ~/trading-ml-studio && tar -xzf ~/trading-ml-studio.tar.gz -C ~/trading-ml-studio
rm ~/trading-ml-studio.tar.gz
```

### B. Via GitHub (cleaner for ongoing updates)
On your laptop, push to a private GitHub repo (one-time). On the VM:
```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/<you>/trading-ml-studio.git ~/trading-ml-studio
```

## 5. Run the bootstrap script
```bash
cd ~/trading-ml-studio
bash deploy/setup-vm.sh
```
This installs Python + venv, adds 2 GB swap (e2-micro has only 1 GB RAM!),
pip-installs the backend, runs the test suite, writes a `.env` template,
and installs a systemd unit.

## 6. Add your Alpaca keys
```bash
nano ~/trading-ml-studio/backend/.env
```
Fill in `ALPACA_API_KEY` and `ALPACA_SECRET_KEY` (the **paper** ones, prefixed
`PK…`). Save (Ctrl+O, Enter, Ctrl+X).

## 7. Start the service (24/7)
```bash
sudo systemctl start tradingml
sudo systemctl status tradingml   # should show 'active (running)'
journalctl -u tradingml -f         # tail logs (Ctrl+C to exit)
```
On the VM, sanity check:
```bash
curl http://127.0.0.1:8000/health   # {"status":"ok"}
```
From your laptop:
```bash
curl http://<VM_EXTERNAL_IP>:8000/health
```
External IP is on the VM list page in the console.

## 8. Verify the live bot
Same flow as locally — use the swagger UI at `http://<VM_IP>:8000/docs`:
- `POST /api/models` to create a model on TSLA
- `POST /api/models/{id}/train` (a few minutes on the small CPU — be patient)
- `POST /api/models/{id}/live/start`
- `POST /api/models/{id}/live/tick-now` to force an immediate tick
- `GET /api/models/{id}/equity?source=live` to confirm a new equity point

The bot will now tick every 15 min during US market hours, indefinitely.
If the VM restarts, `rehydrate_on_startup` re-registers live bots.

## 9. Frontend (pick one)

### A. Host frontend separately on Cloudflare Pages (recommended, free)
On your laptop:
```powershell
cd "C:\Users\user\Desktop\trading stuff\frontend"
# Set the API URL to the VM in a .env.production
echo VITE_API_URL=http://<VM_EXTERNAL_IP>:8000 > .env.production
npm run build
```
Then drag-drop `frontend/dist/` into Cloudflare Pages, or use `wrangler pages
deploy dist`. (Requires one more code tweak so the client uses
`VITE_API_URL` instead of relative paths — ask me and I'll ship it.)

### B. Build on the VM, serve from FastAPI
Install Node on the VM, `cd frontend && npm install && npm run build`, then
mount `frontend/dist` from FastAPI. (Slightly more memory-hungry during
build — but no second host.) Ask me and I'll wire it up.

### C. Run frontend from your laptop pointing at the VM
Edit `frontend/vite.config.ts` proxy target from `http://localhost:8000` to
`http://<VM_IP>:8000`. Then `npm run dev` locally. Simplest, but the UI is
only available when your laptop is on.

## 10. Optional but smart

- **HTTPS** via Caddy: `sudo apt install caddy`, then a tiny
  `/etc/caddy/Caddyfile` pointing your-name.example.com → `127.0.0.1:8000`.
  Caddy auto-issues Let's Encrypt certs.
- **Free domain**: get a `yourname.duckdns.org` and point it at the VM IP, then
  Caddy gives you HTTPS at that subdomain.
- **Backup**: `0 4 * * * sqlite3 ~/trading-ml-studio/backend/data/trading.db ".backup ~/backups/trading-$(date +\%F).db"` in your crontab.

## Common issues

| Symptom | Fix |
|---|---|
| `pip install` killed mid-way | Swap not active; re-run `setup-vm.sh` or `sudo swapon /swapfile`. |
| `curl` from laptop hangs | Firewall rule for port 8000 not applied; double-check Step 2. |
| Service won't start | `journalctl -u tradingml -n 100` to see the traceback. Usually a typo in `.env`. |
| Model training OOM-kills the bot | Either set `MemoryMax=1900M` and upgrade to `e2-small`, or train smaller models (fewer features / lower `n_estimators`). |
| Bot stays at $100k forever | Model is predicting "flat" every tick. That's a model-skill problem, not a deploy bug. Try different features or training history length. |
