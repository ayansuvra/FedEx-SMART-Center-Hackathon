"""Generic, read-only investigation tools exposed to the model.

None of these tools knows about any specific incident: they are the same
questions an on-call engineer asks of any platform (what changed, what is
anomalous, what do the logs say, what depends on what, has this happened
before). Execution goes through ``Toolbox.execute`` which redacts, scans for
injected instructions, assigns an evidence ID and wraps the result as
untrusted data.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

from langchain_core.tools import StructuredTool

from . import guard
from .connectors.base import ReadOnlyViolation, fmt_ts, parse_ts, window
from .connectors.sources import (EventsConnector, GitConnector, KnowledgeConnector, LineageConnector,
                                 LogsConnector, MetricsConnector)
from .redact import redact
from .schemas import Evidence


class Toolbox:
    def __init__(self, platform_root: Path, reference_time: datetime, max_chars: int = 6000):
        root = Path(platform_root)
        self.now = reference_time
        self.max_chars = max_chars
        self.logs = LogsConnector(root)
        self.metrics = MetricsConnector(root)
        self.events = EventsConnector(root)
        self.git = GitConnector(root)
        self.lineage = LineageConnector(root)
        self.kb = KnowledgeConnector(root)
        self._fns = {f.__name__: f for f in self._tool_functions()}
        self.tools = [StructuredTool.from_function(f) for f in self._fns.values()]

    # ------------------------------------------------------------------ #
    # Tool functions. Signatures and docstrings become the model's schema.
    # Times are ISO-8601 UTC strings; omitted windows default around the signal.
    # ------------------------------------------------------------------ #
    def _tool_functions(self):
        tb = self

        def list_components() -> str:
            """List every platform component (pipelines, jobs, datasets, services) with type, owner and upstream dependencies."""
            return tb.lineage.list_components()

        def get_dependencies(component: str, direction: str = "both") -> str:
            """Trace lineage for a component. direction: 'upstream' (what it depends on), 'downstream' (what it impacts) or 'both'."""
            return tb.lineage.dependencies(component, direction)

        def search_logs(query: str = "", component: str | None = None, min_severity: str | None = None,
                        start: str | None = None, end: str | None = None, limit: int = 25) -> str:
            """Search application/pipeline logs by keywords (any term matches), optional component, minimum severity
            (INFO, WARNING, ERROR, CRITICAL) and time window. Returns counts, first/last occurrence and sample lines."""
            return tb.logs.search(query, component, min_severity, start, end, min(int(limit), 60), tb.now)

        def log_volume(component: str | None = None, start: str | None = None, end: str | None = None) -> str:
            """Hourly log counts by severity, to see when errors started or stopped. Defaults to the 48h before the signal."""
            return tb.logs.error_histogram(component, start, end, 60, tb.now + timedelta(hours=1))

        def list_metrics(component: str | None = None) -> str:
            """List available metric series (component, metric name, time range)."""
            return tb.metrics.list_metrics(component)

        def get_metric(component: str, metric: str, start: str | None = None, end: str | None = None) -> str:
            """Get one metric series with its earlier baseline, z-scores and the first anomalous point. Use exact names from list_metrics."""
            s, e = window(start, end, tb.now + timedelta(hours=1), 12)
            return tb.metrics.get_series(component, metric, fmt_ts(s), fmt_ts(e))

        def scan_metric_anomalies(start: str | None = None, end: str | None = None) -> str:
            """Scan ALL metric series for deviations from their own baseline in a window. Good for blast radius and
            for telling a real incident from noise. Defaults to the 6h before the signal."""
            s, e = window(start, end, tb.now + timedelta(minutes=30), 6)
            return tb.metrics.scan_anomalies(fmt_ts(s), fmt_ts(e))

        def list_alerts(start: str | None = None, end: str | None = None, component: str | None = None) -> str:
            """List alerts that fired or resolved in a window (defaults to the 72h before the signal)."""
            return tb.events.alerts(start, end, component, tb.now + timedelta(hours=1))

        def recent_changes(start: str | None = None, end: str | None = None) -> str:
            """Unified, time-ordered change timeline: git commits, deployments and admin/audit events
            (IAM, config, infrastructure). Defaults to the 72h before the signal. Use this early: most incidents follow a change."""
            s, e = window(start, end, tb.now + timedelta(hours=1), 72)
            rows = []
            for c in tb.git.commit_records(s, e):
                rows.append((c["timestamp"], f"COMMIT {c['sha']} by {c['author']}: {c['subject']}"))
            for d in tb.events.deployments(fmt_ts(s), fmt_ts(e)):
                rows.append((d.get("timestamp"), f"DEPLOY {d.get('component')} version={d.get('version')} "
                                                 f"commit={d.get('commit')} by={d.get('deployed_by')} {d.get('notes', '')}"))
            audit = tb.events.audit("", fmt_ts(s), fmt_ts(e), 200)
            if not audit.startswith(("SOURCE UNAVAILABLE", "No audit")):
                for line in audit.splitlines()[1:]:
                    ts = line[1:line.index("]")] if line.startswith("[") else ""
                    rows.append((ts, "AUDIT " + line[line.index("]") + 2:] if "]" in line else line))
            if not rows:
                return f"No commits, deployments or audit events between {fmt_ts(s)} and {fmt_ts(e)}."
            rows.sort(key=lambda r: parse_ts(r[0]) or s)
            return f"{len(rows)} changes between {fmt_ts(s)} and {fmt_ts(e)}:\n" + "\n".join(
                f"[{fmt_ts(parse_ts(t)) if parse_ts(t) else t}] {txt}" for t, txt in rows)

        def search_audit_logs(query: str = "", start: str | None = None, end: str | None = None) -> str:
            """Search admin/audit activity (IAM policy changes, key rotations, config/infrastructure edits) by keyword."""
            return tb.events.audit(query, start, end, 40, tb.now + timedelta(hours=1))

        def list_commits(since: str | None = None, until: str | None = None, path: str | None = None) -> str:
            """List git commits (with changed files) in the platform repository, optionally for one path."""
            return tb.git.commits(since, until, path)

        def show_commit(ref: str) -> str:
            """Show a commit's metadata and full diff, by short or long SHA."""
            return tb.git.show(ref)

        def read_repo_file(path: str, ref: str = "HEAD") -> str:
            """Read a file (code, SQL, config, infrastructure) from the repository at a ref (default HEAD; use 'SHA~1' for the previous version)."""
            return tb.git.read_file(path, ref)

        def list_repo_files(path: str = "") -> str:
            """List files in the repository, optionally under a directory."""
            return tb.git.list_files(path)

        def search_knowledge_base(query: str) -> str:
            """BM25 search over past incidents, postmortems, runbooks and data contracts."""
            return tb.kb.search(query)

        def read_document(name: str) -> str:
            """Read a full knowledge-base document or data contract by the name search_knowledge_base returned (e.g. kb/xyz.md)."""
            return tb.kb.read(name)

        return [list_components, get_dependencies, search_logs, log_volume, list_metrics, get_metric,
                scan_metric_anomalies, list_alerts, recent_changes, search_audit_logs, list_commits,
                show_commit, read_repo_file, list_repo_files, search_knowledge_base, read_document]

    # ------------------------------------------------------------------ #
    def execute(self, name: str, args: dict, evidence_id: str) -> tuple[Evidence, str]:
        """Run one tool call and return (evidence record, text for the model)."""
        fn = self._fns.get(name)
        if fn is None:
            raw = f"Unknown tool {name!r}. Available: {', '.join(self._fns)}"
        else:
            try:
                raw = fn(**(args or {}))
            except ReadOnlyViolation as exc:
                raw = f"BLOCKED (read-only policy): {exc}"
            except TypeError as exc:
                raw = f"Bad arguments for {name}: {exc}"
            except Exception as exc:  # tools must never crash the investigation
                raw = f"Tool error in {name}: {type(exc).__name__}: {exc}"
        raw = str(raw)
        if len(raw) > self.max_chars:
            raw = raw[: self.max_chars] + f"\n... [truncated {len(raw) - self.max_chars} chars; narrow the query]"
        text, n = redact(raw)
        flags = guard.scan(text)
        ev = Evidence(evidence_id=evidence_id, tool=name, args=args or {}, source=_SOURCE.get(name, name),
                      content=text, redactions=n, injection_flags=flags)
        return ev, guard.wrap(evidence_id, ev.source, text, flags)


_SOURCE = {
    "list_components": "lineage", "get_dependencies": "lineage", "search_logs": "logs", "log_volume": "logs",
    "list_metrics": "metrics", "get_metric": "metrics", "scan_metric_anomalies": "metrics",
    "list_alerts": "alerts", "recent_changes": "git+deployments+audit", "search_audit_logs": "audit",
    "list_commits": "git", "show_commit": "git", "read_repo_file": "git", "list_repo_files": "git",
    "search_knowledge_base": "knowledge_base", "read_document": "knowledge_base",
}
