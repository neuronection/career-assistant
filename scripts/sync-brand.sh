#!/usr/bin/env bash
# Sync canonical brand assets to derived copies: assets/ is the single source
# of truth for the approved brand kit (matte 3D PNG renders only);
# frontend/public/ holds the Vite-served favicon, touch icon and app-icon
# copies derived from it. No SVG logo, favicon or wordmark files belong in
# either public tree. Run after changing any asset in assets/.
#
# Usage:
#   scripts/sync-brand.sh           # copy canonical -> derived, remove old SVGs
#   scripts/sync-brand.sh --check   # verify byte-identical copies, no writes
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ASSETS=(
  icon-512.png
  icon-192.png
  icon-32.png
  icon-16.png
  favicon.ico
  apple-touch-icon.png
)
OBSOLETE_SVG=(
  icon.svg
  icon-light.svg
)

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
  exit 0
fi

list_svgs() {
  find "$ROOT/assets" "$ROOT/frontend/public" -maxdepth 1 -type f -name '*.svg' \
    -print 2>/dev/null | sort
}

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
  while IFS= read -r svg; do
    [[ -z "$svg" ]] && continue
    echo "sync-brand: SVG logo asset is not allowed: ${svg#"$ROOT"/}" >&2
    status=1
  done < <(list_svgs)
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

for name in "${OBSOLETE_SVG[@]}"; do
  if [[ -e "$ROOT/frontend/public/$name" ]]; then
    rm -f "$ROOT/frontend/public/$name"
    echo "sync-brand: removed obsolete frontend/public/$name"
  fi
done

for name in "${ASSETS[@]}"; do
  src="$ROOT/assets/$name"
  if [[ ! -f "$src" ]]; then
    echo "sync-brand: missing canonical asset assets/$name" >&2
    exit 1
  fi
  cp "$src" "$ROOT/frontend/public/$name"
  echo "sync-brand: assets/$name -> frontend/public/$name"
done

if [[ -n "$(list_svgs)" ]]; then
  echo "sync-brand: SVG logo assets are not allowed in assets/ or frontend/public/" >&2
  list_svgs >&2
  exit 1
fi
