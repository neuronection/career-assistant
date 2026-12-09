#!/usr/bin/env bash
# Type-check only the staged backend modules that mypy's clean wall owns.
# pre-commit passes the staged paths as arguments; no arguments means a no-op.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"

files=()
for path in "$@"; do
  rel="${path#backend/}"
  case "$rel" in
    app/*.py) files+=("$rel") ;;
  esac
done
if [[ ${#files[@]} -eq 0 ]]; then
  exit 0
fi
exec uv run --no-sync mypy "${files[@]}"
