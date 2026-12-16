#!/usr/bin/env bash
# Sync canonical brand assets to derived copies: assets/ is the single source
# of truth for the approved brand kit; frontend/public/ holds the Vite-served
# favicon, touch icon, app icon and UI logo copies derived from it. Run after
# changing any asset in assets/.
#
# Usage:
#   scripts/sync-brand.sh           # copy canonical -> derived
#   scripts/sync-brand.sh --check   # verify byte-identical copies, no writes
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ASSETS=(
  icon.svg
  icon-light.svg
  favicon.ico
  apple-touch-icon.png
  icon-512.png
)

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
fi

if [[ "${1:-}" == "--check" ]]; then
  status=0
  for name in "${ASSETS[@]}"; do
    src="$ROOT/assets/$name"
    dst="$ROOT/frontend/public/$name"
    if [[ ! -f "$src" ]]; then
      echo "sync-brand: missing canonical asset assets/$name" >&2
      status=1
    elif [[ ! -f "$dst" ]]; then
      echo "sync-brand: missing derived copy frontend/public/$name" >&2
      status=1
    elif ! cmp -s "$src" "$dst"; then
      echo "sync-brand: frontend/public/$name differs from assets/$name" >&2
      status=1
    fi
  done
  if [[ "$status" -eq 0 ]]; then
    echo "sync-brand: derived copies match canonical assets — OK"
  else
    echo "sync-brand: run scripts/sync-brand.sh to update derived copies." >&2
  fi
  exit "$status"
fi

if [[ $# -gt 0 ]]; then
  echo "sync-brand: unknown argument: $1" >&2
  exit 2
fi

for name in "${ASSETS[@]}"; do
  src="$ROOT/assets/$name"
  if [[ ! -f "$src" ]]; then
    echo "sync-brand: missing canonical asset assets/$name" >&2
    exit 1
  fi
  cp "$src" "$ROOT/frontend/public/$name"
  echo "sync-brand: assets/$name -> frontend/public/$name"
done
