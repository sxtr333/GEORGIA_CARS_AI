#!/usr/bin/env bash
# Wait until Telegram API is reachable (VPN/network may need time after boot).
set -euo pipefail

ENV_FILE="/home/vitamind/georgia-car-bot/.env"
if [[ -f "${ENV_FILE}" ]]; then
  # shellcheck disable=SC1090
  source "${ENV_FILE}"
fi

TOKEN="${BOT_TOKEN:-}"
if [[ -z "${TOKEN}" ]]; then
  echo "BOT_TOKEN not set" >&2
  exit 1
fi

URL="https://api.telegram.org/bot${TOKEN}/getMe"

for _ in $(seq 1 60); do
  if curl -4 -sf --max-time 8 "${URL}" >/dev/null 2>&1; then
    exit 0
  fi
  sleep 3
done

echo "Telegram API not reachable after 180s" >&2
exit 1
