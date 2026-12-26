"""Reasoning traces (deliverable D4) and usage accounting (deliverable D6)."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from .redact import redact
from .schemas import utcnow


class Tracer:
    def __init__(self, out_dir: Path):
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.out_dir / "trace.jsonl"
        self._lock = threading.Lock()
        self.listeners: list = []  # e.g. the UI, for a live view

    def log(self, kind: str, **data) -> None:
        rec = {"ts": utcnow(), "kind": kind, **data}
        line, _ = redact(json.dumps(rec, default=str, ensure_ascii=False))
        with self._lock, open(self.path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        for fn in self.listeners:
            try:
                fn(json.loads(line))
            except Exception:
                pass


def usage_from_message(msg, model: str) -> dict:
    """Token usage from a LangChain AIMessage, keyed by model."""
    meta = getattr(msg, "usage_metadata", None) or {}
    return {model: {"calls": 1, "input_tokens": int(meta.get("input_tokens", 0) or 0),
                    "output_tokens": int(meta.get("output_tokens", 0) or 0),
                    "total_tokens": int(meta.get("total_tokens", 0) or 0)}}


def merge_usage(a: dict | None, b: dict | None) -> dict:
    out = json.loads(json.dumps(a or {}))
    for model, vals in (b or {}).items():
        if not isinstance(vals, dict):
            out[model] = out.get(model, 0) + vals
            continue
        cur = out.setdefault(model, {})
        for k, v in vals.items():
            cur[k] = cur.get(k, 0) + v
    return out
