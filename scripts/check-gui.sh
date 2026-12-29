#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
export ELEMENT_HOME="$(mktemp -d)"
.venv/bin/element serve --port 8767 > "$ELEMENT_HOME/api.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for i in {1..60}; do
  if curl -sf http://127.0.0.1:8767/api/health >/dev/null; then break;fi
  sleep 1
done
node interface/tests/campaign.mjs
