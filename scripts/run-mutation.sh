#!/usr/bin/env bash
# Mutation baseline for the four CV-core modules (plan 238, D2).
# Weekly + on CV changes; budgeted, report-first. A timed-out or incomplete run
# fails the ratchet instead of recording a partial score.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
uv run mutmut run --max-children "${MUTMUT_CHILDREN:-4}"
uv run mutmut export-cicd-stats
baseline="$ROOT/contracts/mutation-baseline.json"
if [[ -n "${BASE_REF:-}" ]]; then
  if git -C "$ROOT" cat-file -e "origin/${BASE_REF}:contracts/mutation-baseline.json" 2>/dev/null; then
    baseline="$ROOT/contracts/.mutation-baseline.base.json"
    git -C "$ROOT" show "origin/${BASE_REF}:contracts/mutation-baseline.json" > "$baseline"
  elif ! git -C "$ROOT" rev-parse --verify "origin/${BASE_REF}" >/dev/null 2>&1; then
    echo "run-mutation: cannot read base ref origin/${BASE_REF}" >&2
    exit 1
  fi
fi
uv run python ../scripts/check-mutation-ratchet.py \
  --stats mutants/mutmut-cicd-stats.json --baseline "$baseline"
