"""Frozen-aware paths for family contracts and other bundle resources."""

from __future__ import annotations

import sys
from pathlib import Path


def contracts_dir() -> Path:
    """Return the vendored contracts directory in source and frozen builds."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        return base / "contracts"
    return Path(__file__).resolve().parents[3] / "contracts"
