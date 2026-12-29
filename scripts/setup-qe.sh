#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
mkdir -p .element/archives
if [[ ! -x .element/qe-env/bin/pw.x ]]; then
    mamba create -y -p "$PWD/.element/qe-env" --file verification/qe-osx-arm64.lock
fi
pin=8f630aadb55097e3b456a4a7c49b0aabafb5c4b8ef586ff15fe247f98361d39e
if [[ ! -e .element/archives/Si.UPF ]]; then
  curl -fLsS --max-time 180 https://pseudopotentials.quantum-espresso.org/upf_files/Si.pbe-n-kjpaw_psl.1.0.0.UPF -o .element/archives/Si.UPF.partial
  echo "$pin  .element/archives/Si.UPF.partial" | shasum -a 256 -c -
  mv .element/archives/Si.UPF.partial .element/archives/Si.UPF
fi
echo "$pin  .element/archives/Si.UPF" | shasum -a 256 -c -
