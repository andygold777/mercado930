#!/usr/bin/env bash
# Idempotent Mercado 930 Vultr setup. Safe to re-run.
# Preserves an existing /etc/mercado930.env and never overwrites secrets.
set -euo pipefail

REPO_SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_DIR="${APP_DIR:-/opt/mercado930}"
ENV_FILE="${ENV_FILE:-/etc/mercado930.env}"
DATA_DIR="${DATA_DIR:-/var/lib/mercado930}"
UNIT_DIR="${UNIT_DIR:-/etc/systemd/system}"
SERVICE_USER="${SERVICE_USER:-mercado930}"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "Run as root: sudo bash deploy/vultr/install.sh" >&2
  exit 1
fi

if ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
  useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin "$SERVICE_USER"
fi

mkdir -p "$APP_DIR" "$DATA_DIR" "$APP_DIR/bot/cache" "$APP_DIR/automation/state"
if [[ "$REPO_SRC" != "$APP_DIR" ]]; then
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete \
      --exclude '.git/' \
      --exclude '.venv/' \
      --exclude 'output/' \
      --exclude 'bot/cache/' \
      "$REPO_SRC/" "$APP_DIR/"
  else
    cp -a "$REPO_SRC/." "$APP_DIR/"
  fi
fi

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
if [[ -f "$APP_DIR/bot/requirements.txt" ]]; then
  "$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/bot/requirements.txt"
fi
if [[ -f "$APP_DIR/automation/requirements.txt" ]]; then
  "$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/automation/requirements.txt"
fi

if [[ ! -f "$ENV_FILE" ]]; then
  install -m 600 "$REPO_SRC/deploy/vultr/mercado930.env.example" "$ENV_FILE"
  echo "Created $ENV_FILE from the example. Add secrets before starting services."
else
  echo "Preserved existing $ENV_FILE"
fi
chmod 600 "$ENV_FILE" || true

install -m 644 "$REPO_SRC/deploy/vultr/mercado930-bot.service" "$UNIT_DIR/mercado930-bot.service"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-tracker.service" "$UNIT_DIR/mercado930-tracker.service"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-premarket.service" "$UNIT_DIR/mercado930-premarket.service"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-premarket.timer" "$UNIT_DIR/mercado930-premarket.timer"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-shorts.service" "$UNIT_DIR/mercado930-shorts.service"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-shorts.timer" "$UNIT_DIR/mercado930-shorts.timer"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-dispatch.service" "$UNIT_DIR/mercado930-dispatch.service"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-dispatch.timer" "$UNIT_DIR/mercado930-dispatch.timer"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-weekly-digest.service" "$UNIT_DIR/mercado930-weekly-digest.service"
install -m 644 "$REPO_SRC/deploy/vultr/mercado930-weekly-digest.timer" "$UNIT_DIR/mercado930-weekly-digest.timer"

chown -R "$SERVICE_USER:$SERVICE_USER" "$APP_DIR" "$DATA_DIR"

systemctl daemon-reload
systemctl enable mercado930-bot.service mercado930-tracker.service
systemctl enable mercado930-premarket.timer mercado930-dispatch.timer mercado930-weekly-digest.timer
# Local Shorts rendering stays available for larger hosts, but a 1 GB VPS
# should keep mercado930-shorts.timer disabled and use the dispatch timer.
systemctl disable mercado930-shorts.timer >/dev/null 2>&1 || true

if grep -q '^MERCADO930_BOT_TOKEN=.\+' "$ENV_FILE"; then
  systemctl restart mercado930-bot.service mercado930-tracker.service
  systemctl start mercado930-premarket.timer mercado930-dispatch.timer mercado930-weekly-digest.timer
  echo "Services restarted."
else
  echo "Token missing in $ENV_FILE — units enabled, not started."
fi

echo "Done. Logs: journalctl -u mercado930-bot.service -f"
