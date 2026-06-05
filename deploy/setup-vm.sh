#!/usr/bin/env bash
# Bootstrap a fresh Debian 12 / Ubuntu 24.04 VM (GCP e2-micro, Oracle Always
# Free, etc.) for the Trading ML Studio backend. Idempotent — safe to re-run.
# Run as: bash deploy/setup-vm.sh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_DIR="$PROJECT_DIR/backend"

echo "==> Project root: $PROJECT_DIR"

# ── 1. System packages ────────────────────────────────────────────────
echo "==> Installing system packages"
sudo apt-get update -q
sudo DEBIAN_FRONTEND=noninteractive apt-get install -yq \
  python3 python3-venv python3-pip \
  build-essential git curl

# ── 2. Swap (e2-micro is 1 GB RAM — XGBoost training will need headroom) ─
if ! sudo swapon --show | grep -q '/swapfile'; then
  echo "==> Creating 2 GB swap file"
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
else
  echo "==> Swap already configured"
fi

# ── 3. Python venv + backend install ──────────────────────────────────
cd "$BACKEND_DIR"
if [ ! -d .venv ]; then
  echo "==> Creating venv with $(python3 --version)"
  python3 -m venv .venv
fi
echo "==> Installing backend dependencies"
# Many small VMs (e.g. GCP e2-micro Debian 12) mount /tmp as a 1 GB tmpfs.
# Unpacking xgboost + scikit-learn + pandas wheels can blow past that and
# fail with "No space left on device" even though the real disk has 20+ GB
# free. Redirect pip's temp dir to a real-disk location for the duration of
# this install.
mkdir -p "$HOME/.pip-tmp"
export TMPDIR="$HOME/.pip-tmp"
./.venv/bin/python -m pip install --upgrade pip -q
./.venv/bin/python -m pip install -e ".[dev]" -q
unset TMPDIR

# ── 4. Smoke test ─────────────────────────────────────────────────────
echo "==> Smoke test: running backend tests"
./.venv/bin/python -m pytest -q -p no:warnings || {
  echo "!! Tests failed. Fix before deploying as a service."; exit 1; }

# ── 5. .env template (only created if missing) ────────────────────────
if [ ! -f "$BACKEND_DIR/.env" ]; then
  echo "==> Writing .env template (you must fill in Alpaca keys)"
  cat > "$BACKEND_DIR/.env" <<EOF
DATA_SOURCE=alpaca
TRADING_MODE=paper
ALPACA_API_KEY=
ALPACA_SECRET_KEY=
ALPACA_PAPER_ENDPOINT=https://paper-api.alpaca.markets
DB_PATH=data/trading.db
REHYDRATE_ON_STARTUP=true
EOF
  echo
  echo "!! Edit $BACKEND_DIR/.env and add your Alpaca paper-trading keys"
  echo "   (nano $BACKEND_DIR/.env), then re-run this script or jump to step 6."
fi

# ── 6. Systemd service (install if not present) ───────────────────────
SVC_FILE=/etc/systemd/system/tradingml.service
if [ ! -f "$SVC_FILE" ]; then
  echo "==> Installing systemd unit at $SVC_FILE"
  sudo sed "s|@PROJECT@|$PROJECT_DIR|g; s|@USER@|$USER|g" \
    "$PROJECT_DIR/deploy/tradingml.service" | sudo tee "$SVC_FILE" >/dev/null
  sudo systemctl daemon-reload
  sudo systemctl enable tradingml
fi

echo
echo "==> Done. Next:"
echo "   1. (If not already)  nano $BACKEND_DIR/.env   # add Alpaca keys"
echo "   2. sudo systemctl start tradingml"
echo "   3. sudo systemctl status tradingml   # confirm running"
echo "   4. curl http://127.0.0.1:8000/health  # should print {\"status\":\"ok\"}"
echo "   5. Open port 8000 in the GCP firewall (instructions in docs)."
