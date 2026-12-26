"""Read-only connector base.

Rule R1: the agent is read-only against every system it investigates. Every
connector therefore:
  * exposes read methods only (there is no write, update or delete method anywhere);
  * opens files in text read mode, resolved inside the bundle root (no path escape);
  * opens SQLite with ``mode=ro`` and ``PRAGMA query_only``;
  * runs git through an allow-list of read-only subcommands.
Every call is appended to an audit log by the tool layer.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path


class ReadOnlyViolation(PermissionError):
    pass


def parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        # accept "2026-12-20 10:00" and plain dates
        dt = datetime.fromisoformat(v.replace(" ", "T"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def fmt_ts(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def window(start: str | None, end: str | None, default_end: datetime | None, default_hours: int = 24):
    e = parse_ts(end) or default_end or datetime.now(timezone.utc)
    s = parse_ts(start) or (e - timedelta(hours=default_hours))
    return s, e


class Connector:
    """Base class: holds the bundle's platform root and a safe path resolver."""

    name = "connector"

    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def _safe_path(self, *parts: str) -> Path:
        p = (self.root.joinpath(*parts)).resolve()
        if self.root not in p.parents and p != self.root:
            raise ReadOnlyViolation(f"path escapes the investigated system: {'/'.join(parts)}")
        return p

    def _read_text(self, path: Path) -> str:
        # text read mode only; never 'w', 'a' or '+'
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
