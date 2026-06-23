#!/usr/bin/env python3
"""Shared utilities for PaperAtlas pipeline modules.

Provides common I/O helpers, logging, and text processing used across
all pipeline stages.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any


def load_json(path: Path, default: Any = None) -> Any:
    """Load a JSON file, returning *default* if it doesn't exist or is unreadable."""
    if default is None:
        default = {}
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, payload: Any) -> None:
    """Write *payload* as pretty-printed JSON to *path*, creating parents as needed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def log(message: str) -> None:
    """Print a timestamped log line to stdout."""
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{stamp}] {message}", flush=True)


def collapse_space(text: str) -> str:
    """Collapse repeated whitespace into single spaces and strip."""
    return " ".join(str(text or "").split()).strip()
