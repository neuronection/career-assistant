#!/usr/bin/env python3
"""Check the mutation score never drops below the recorded baseline.

Mutmut's CI/CD stats are ``{"total", "killed", "timeout", "survived",
"skipped", ...}``. The score counts killed + timeout over tested mutants. A
missing or incomplete stats file is a failure; a null baseline is the one-time
introduction (record the score, pass); after that the score may only rise.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def score(stats: dict) -> float:
    tested = int(stats.get("total", 0)) - int(stats.get("skipped", 0))
    if tested <= 0:
        raise SystemExit("check-mutation-ratchet: no tested mutants (incomplete run)")
    return ((int(stats.get("killed", 0)) + int(stats.get("timeout", 0)))
            / tested) * 100


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stats", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--update", action="store_true")
    args = parser.parse_args(argv)
    stats_path = Path(args.stats)
    if not stats_path.is_file():
        print(f"check-mutation-ratchet: missing {stats_path}", file=sys.stderr)
        return 1
    current = score(json.loads(stats_path.read_text(encoding="utf-8")))
    baseline_path = Path(args.baseline)
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    recorded = baseline.get("score")
    if recorded is None:
        if args.update:
            baseline["score"] = round(current, 2)
            baseline_path.write_text(json.dumps(baseline, indent=2) + "\n")
            print(f"mutation baseline recorded at {current:.2f}%")
        else:
            print(f"mutation baseline pending; current score {current:.2f}% "
                  f"(rerun with --update to record it)")
        return 0
    if current + 1e-9 < float(recorded):
        print(f"check-mutation-ratchet: {current:.2f}% < baseline "
              f"{float(recorded):.2f}%", file=sys.stderr)
        return 1
    print(f"mutation score {current:.2f}% (baseline {float(recorded):.2f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
