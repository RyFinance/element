#!/bin/bash
# Install from lockfiles. Nothing outside this checkout except user tool caches.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:/opt/homebrew/bin:$PATH"
umask 077
if [[ $(uname -s) != Darwin || $(uname -m) != arm64 ]]; then
  echo "This installer targets macOS on Apple Silicon." >&2
  exit 1
fi
if ! command -v uv >/dev/null || ! command -v npm >/dev/null; then
  echo "Install uv and Node.js first. With Homebrew use 'brew install uv node'." >&2
  exit 1
fi
uv sync --frozen --python 3.11
npm --prefix interface ci --no-audit --no-fund
npm --prefix interface run build
.venv/bin/element doctor
bash scripts/build-desktop.sh
echo "Setup complete. Open Element.app or run ./Element.command"
