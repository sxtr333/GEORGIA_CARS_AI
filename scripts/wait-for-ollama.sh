#!/usr/bin/env bash
# Wait until Ollama HTTP API is up (used by systemd ExecStartPre).
set -euo pipefail

URL="${OLLAMA_URL:-http://127.0.0.1:11434}"
URL="${URL%/}"

for _ in $(seq 1 90); do
  if curl -sf "${URL}/api/tags" >/dev/null 2>&1; then
    exit 0
  fi
  sleep 2
done

echo "Ollama not ready at ${URL} after 180s" >&2
exit 1
