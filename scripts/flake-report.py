#!/usr/bin/env python3
"""Summarize e2e retries from JUnit without leaking failure text.

Only the test id, attempt count, retry count and a failure id are emitted.
Messages, tracebacks, console lines and URLs are deliberately excluded.

Usage:
  python3 scripts/flake-report.py --junit test-results/e2e.xml --out test-results/flake-report.md
  python3 scripts/flake-report.py --self-test
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path


def summarize(junit: Path) -> str:
    root = ET.parse(junit).getroot()
    cases = list(root.iter("testcase"))
    attempts = Counter()
    failed = Counter()
    for case in cases:
        key = f"{case.get('classname') or ''}::{case.get('name') or ''}"
        attempts[key] += 1
        if case.find("failure") is not None or case.find("error") is not None:
            failed[key] += 1
    lines = ["# E2E flake report", "",
             f"- test cases: {len(cases)}",
             f"- unique tests: {len(attempts)}", ""]
    flaky = [(key, attempts[key], failed[key]) for key in sorted(attempts)
             if attempts[key] > 1]
    if flaky:
        lines += ["| test | runs | retries | failed attempts |",
                  "|---|---|---|---|"]
        for key, runs, fails in flaky:
            lines.append(f"| `{key}` | {runs} | {runs - 1} | {fails} |")
    else:
        lines.append("No retried tests in this run.")
    return "\n".join(lines) + "\n"


def self_test() -> int:
    xml = """<testsuite>
      <testcase classname="e2e.test_cv" name="test_a">
        <failure message="token=SHOULD_NOT_APPEAR">trace SHOULD_NOT_APPEAR</failure>
      </testcase>
      <testcase classname="e2e.test_cv" name="test_a"/>
      <testcase classname="e2e.test_cv" name="test_b"/>
    </testsuite>"""
    with tempfile.TemporaryDirectory(prefix="flake-") as tmp:
        source = Path(tmp) / "e2e.xml"
        source.write_text(xml, encoding="utf-8")
        report = summarize(source)
        if "SHOULD_NOT_APPEAR" in report:
            print("flake-report self-test: leaked failure text", file=sys.stderr)
            return 1
        if "test_a" not in report or "| 2 | 1 |" not in report:
            print("flake-report self-test: retry not counted", file=sys.stderr)
            return 1
    print("flake-report self-test: OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit")
    parser.add_argument("--out")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)
    if args.self_test:
        return self_test()
    if not args.junit or not args.out:
        parser.error("--junit and --out are required")
    report = summarize(Path(args.junit))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(report, encoding="utf-8")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
