#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
umask 077
if [[ ! -x .venv/bin/element || ! -f interface/dist/index.html ]]; then
    bash scripts/setup.sh
elif [[ ! -x Element.app/Contents/MacOS/Element ]]; then
    bash scripts/build-desktop.sh
fi
exec /usr/bin/open "$PWD/Element.app"
