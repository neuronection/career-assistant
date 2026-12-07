#!/usr/bin/env bash
# Stage the release bootstrap pair: one tag-pinned render plus its alias copy.
#
# The installer contract requires a release to carry
# `career-bootstrap-<tag>.sh` (exact tag) and `career-bootstrap.sh` (the
# version-free alias) with IDENTICAL bytes (contracts/installer/README.md §2).
# Rendering the versioned file and then copying the UNPINNED source to the
# alias publishes a split pair: a piped `curl … | bash` run has no filename,
# so the alias is the only asset that can name the tag — and an unpinned alias
# silently installs the latest release instead.
#
# Render once, copy that render to the alias, and prove the copy. The release
# workflow appends both names to SHA256SUMS and re-proves the pair against the
# uploaded release assets after upload.
#
# Usage:
#   GITHUB_REF_NAME=v1.2.3 bash scripts/stage-bootstrap.sh <dist-dir>
#
# Exit: 0 staged; 1 missing tag/source or the pair does not match.
set -euo pipefail

usage() {
  sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
}

die() { echo "stage-bootstrap: $*" >&2; exit 1; }

DIST="${1:-}"
TAG="${GITHUB_REF_NAME:-}"
if [[ -z "$DIST" || "$DIST" == "-h" || "$DIST" == "--help" ]]; then
  usage
  [[ -n "$DIST" ]] || die "usage: GITHUB_REF_NAME=vX.Y.Z bash scripts/stage-bootstrap.sh <dist-dir>"
  exit 0
fi
[[ -n "$TAG" ]] || die "GITHUB_REF_NAME is required (the tag the assets belong to)"
[[ "$TAG" =~ ^[A-Za-z0-9._-]+$ ]] || die "refusing tag '$TAG': not a safe asset-name component"

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SOURCE="$ROOT/scripts/bootstrap.sh"
[[ -f "$SOURCE" ]] || die "scripts/bootstrap.sh is not generated — nothing to stage"

VERSIONED="$DIST/career-bootstrap-${TAG}.sh"
ALIAS="$DIST/career-bootstrap.sh"
mkdir -p "$DIST"

# The exact-tag asset carries its tag in its content: a piped run has no
# filename, so the version cannot come from the asset name alone.
sed "s|^readonly REF_DEFAULT=\"\"\$|readonly REF_DEFAULT=\"${TAG}\"|" \
  "$SOURCE" > "$VERSIONED"
grep -qxF "readonly REF_DEFAULT=\"${TAG}\"" "$VERSIONED" \
  || die "the rendered script does not pin REF_DEFAULT=${TAG}"

cp "$VERSIONED" "$ALIAS"
cmp -s "$VERSIONED" "$ALIAS" \
  || die "the stable alias is not a byte copy of $(basename "$VERSIONED")"

echo "staged $(basename "$VERSIONED") and $(basename "$ALIAS") (byte-identical, REF_DEFAULT=${TAG})"
