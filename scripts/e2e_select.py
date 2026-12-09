#!/usr/bin/env python3
"""Select e2e specs from changed paths.

The full suite stays the main/release gate; this is a PR/preflight optimisation.
A docs-only diff selects the small `always` set. A CV diff selects every CV
spec (including the chat/reference/profile specs that drive the CV surface).
Any other code or unknown path selects the whole `e2e/` suite, so a mapping gap
degrades to the safe side.

Usage:
  python3 scripts/e2e_select.py --base origin/main
  python3 scripts/e2e_select.py --paths /tmp/paths.txt --json
  python3 scripts/e2e_select.py --self-test
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
E2E = ROOT / "e2e"

ALWAYS = (
    "e2e/test_chat.py",
    "e2e/test_instance_mode.py",
    "e2e/test_i18n.py",
    "e2e/test_ai_settings_surface.py",
)
CV_EXTRA = (
    "e2e/test_chat_cv_bullets.py",
    "e2e/test_chat_cv_reference.py",
    "e2e/test_profile_hitl.py",
)
CV_PREFIXES = (
    "frontend/src/features/cv/",
    "backend/app/services/cv/",
    "frontend/src/api/cv",
    "frontend/src/types/cv",
    "frontend/src/lib/cv",
    "frontend/src/stores/cv",
    "e2e/test_cv",
)
CODE_PREFIXES = ("frontend/", "backend/", "e2e/", "scripts/", ".github/", ".gitea/")
DOC_PREFIXES = ("docs/", "notes/", "audits/", "plans/")
DOC_SUFFIXES = (".md", ".rst", ".txt")
DOC_FILES = ("README", "CHANGELOG", "LICENSE", "CONTRIBUTING")


def _is_doc(path: str) -> bool:
    name = Path(path).name
    return (path.startswith(DOC_PREFIXES)
            or path.endswith(DOC_SUFFIXES)
            or name.startswith(DOC_FILES))


def _is_cv(path: str) -> bool:
    return path.startswith(CV_PREFIXES) or path == "e2e/test_cv.py"


def cv_set() -> list[str]:
    specs = sorted(str(p.relative_to(ROOT)) for p in E2E.glob("test_cv*.py"))
    return sorted(set(specs) | set(CV_EXTRA))


def select(paths: list[str]) -> list[str]:
    if not paths:
        return ["e2e"]
    code = [p for p in paths if not _is_doc(p)]
    if not code:
        return sorted(ALWAYS)
    if any(_is_cv(p) for p in code):
        return sorted(set(cv_set()) | set(ALWAYS))
    if any(p.startswith(CODE_PREFIXES) for p in code):
        return ["e2e"]
    return ["e2e"]


def changed_paths(base: str) -> list[str]:
    proc = subprocess.run(["git", "-C", str(ROOT), "diff", "--name-only",
                           f"{base}...HEAD"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"e2e_select: cannot diff {base}: {proc.stderr.strip()}")
    return [p for p in proc.stdout.splitlines() if p]


def self_test() -> int:
    cases = [
        (["docs/cv.md"], sorted(ALWAYS)),
        (["CHANGELOG.md"], sorted(ALWAYS)),
        (["frontend/src/features/cv/pages/CvStudio.tsx"],
         sorted(set(cv_set()) | set(ALWAYS))),
        (["frontend/src/api/cv.ts"], sorted(set(cv_set()) | set(ALWAYS))),
        (["backend/app/services/cv/cv_service.py"],
         sorted(set(cv_set()) | set(ALWAYS))),
        (["frontend/src/App.tsx"], ["e2e"]),
        (["random/thing.bin"], ["e2e"]),
        ([], ["e2e"]),
    ]
    for paths, expected in cases:
        got = select(paths)
        if got != expected:
            print(f"e2e_select self-test: FAIL {paths} -> {got}, expected {expected}",
                  file=sys.stderr)
            return 1
    if not any("test_chat_cv_bullets.py" in p for p in cv_set()):
        print("e2e_select self-test: FAIL cv set missing bullets", file=sys.stderr)
        return 1
    print("e2e_select self-test: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--paths")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    try:
        paths = (Path(args.paths).read_text(encoding="utf-8").splitlines()
                 if args.paths else changed_paths(args.base))
    except OSError as exc:
        print(f"e2e_select: {exc}", file=sys.stderr)
        return 2
    selected = select([p.strip() for p in paths if p.strip()])
    print(json.dumps(selected) if args.json else " ".join(selected))
    return 0


if __name__ == "__main__":
    sys.exit(main())
