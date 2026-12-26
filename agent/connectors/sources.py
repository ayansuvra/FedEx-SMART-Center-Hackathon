"""Concrete read-only connectors for an incident bundle's platform folder.

Bundle layout (documented in README "Incident bundle format"):

    platform/
      components.yaml      lineage: components, type, upstream, owner
      logs/*.jsonl         {"timestamp","component","severity","message",...}
      metrics.db           SQLite table metrics(ts, component, metric, value)
      audit/*.jsonl        {"timestamp","actor","action","resource","details"}
      deployments.json     [{"timestamp","component","version","commit","deployed_by","notes"}]
      alerts.json          [{"timestamp","name","component","state","value","threshold","message"}]
      repo/                git repository (code, SQL, configs, infra)
      kb/*.md              past incidents, postmortems, runbooks
      contracts/*.yaml     data contracts / schemas

Any of these may be missing; connectors then report that the source is
unavailable so the agent can list it as an evidence gap.
"""
from __future__ import annotations

import json
import math
import os
import re
import sqlite3
import statistics
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import yaml

from .base import Connector, ReadOnlyViolation, fmt_ts, parse_ts, window

SEV_ORDER = {"DEBUG": 0, "INFO": 1, "NOTICE": 2, "WARNING": 3, "WARN": 3, "ERROR": 4, "CRITICAL": 5, "ALERT": 6, "EMERGENCY": 7}


def _jsonl(path: Path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    yield {"timestamp": None, "message": line, "severity": "INFO", "component": "unknown"}


# --------------------------------------------------------------------------- #
class LogsConnector(Connector):
    name = "logs"

    def _records(self):
        d = self.root / "logs"
        if not d.exists():
            return []
        out = []
        for f in sorted(d.glob("*.jsonl")):
            for r in _jsonl(f):
                r.setdefault("component", f.stem)
                out.append(r)
        out.sort(key=lambda r: r.get("timestamp") or "")
        return out

    def search(self, query: str = "", component: str | None = None, min_severity: str | None = None,
               start: str | None = None, end: str | None = None, limit: int = 25, now: datetime | None = None) -> str:
        recs = self._records()
        if not recs:
            return "SOURCE UNAVAILABLE: no logs in this platform."
        s, e = parse_ts(start), parse_ts(end)
        terms = [t.lower() for t in re.findall(r"[\w.\-/:]+", query or "")]
        min_lvl = SEV_ORDER.get((min_severity or "DEBUG").upper(), 0)
        hits = []
        for r in recs:
            ts = parse_ts(r.get("timestamp"))
            if ts and ((s and ts < s) or (e and ts > e)):
                continue
            if component and component.lower() not in str(r.get("component", "")).lower():
                continue
            if SEV_ORDER.get(str(r.get("severity", "INFO")).upper(), 1) < min_lvl:
                continue
            blob = json.dumps(r).lower()
            score = sum(1 for t in terms if t in blob) if terms else 1
            if terms and score == 0:
                continue
            hits.append((score, r))
        if not hits:
            return f"No log entries matched (query={query!r}, component={component}, start={start}, end={end})."
        total = len(hits)
        first, last = hits[0][1].get("timestamp"), hits[-1][1].get("timestamp")
        by_sev = Counter(str(r.get("severity")) for _, r in hits)
        by_msg = Counter(_template(r.get("message", "")) for _, r in hits)
        # keep chronological order, but prefer the best-matching entries when trimming
        if total > limit:
            keep = sorted(hits, key=lambda x: -x[0])[:limit]
            keep_ids = {id(r) for _, r in keep}
            hits = [h for h in hits if id(h[1]) in keep_ids]
        lines = [
            f"{total} matching entries; first={first} last={last}; by severity={dict(by_sev)}",
            "Most frequent message patterns: " + "; ".join(f"{c}x {m[:120]}" for m, c in by_msg.most_common(5)),
            f"Showing {len(hits)}:",
        ]
        for _, r in hits:
            extra = {k: v for k, v in r.items() if k not in ("timestamp", "component", "severity", "message")}
            lines.append(f"[{r.get('timestamp')}] {r.get('component')} {r.get('severity')}: {r.get('message')}"
                         + (f" {json.dumps(extra)}" if extra else ""))
        return "\n".join(lines)

    def error_histogram(self, component: str | None = None, start: str | None = None, end: str | None = None,
                        bucket_minutes: int = 60, now: datetime | None = None) -> str:
        recs = self._records()
        if not recs:
            return "SOURCE UNAVAILABLE: no logs in this platform."
        s, e = window(start, end, now, 48)
        buckets: dict[str, Counter] = defaultdict(Counter)
        for r in recs:
            ts = parse_ts(r.get("timestamp"))
            if not ts or not (s <= ts <= e):
                continue
            if component and component.lower() not in str(r.get("component", "")).lower():
                continue
            b = ts - timedelta(minutes=ts.minute % bucket_minutes, seconds=ts.second, microseconds=ts.microsecond)
            key = f"{fmt_ts(b)} {r.get('component')}"
            buckets[key][str(r.get("severity")).upper()] += 1
        if not buckets:
            return "No log entries in that window."
        lines = [f"Log volume per {bucket_minutes} min bucket (component: counts by severity):"]
        for k in sorted(buckets):
            lines.append(f"{k}: {dict(buckets[k])}")
        return "\n".join(lines[:200])


def _template(msg: str) -> str:
    msg = re.sub(r"\b[0-9a-f]{7,40}\b", "<id>", str(msg))
    return re.sub(r"\d+(\.\d+)?", "<n>", msg)


# --------------------------------------------------------------------------- #
class MetricsConnector(Connector):
    name = "metrics"

    def _conn(self) -> sqlite3.Connection | None:
        p = self.root / "metrics.db"
        if not p.exists():
            return None
        # read-only URI + query_only pragma: writes are impossible from here
        con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        con.execute("PRAGMA query_only = ON")
        return con

    def list_metrics(self, component: str | None = None) -> str:
        con = self._conn()
        if not con:
            return "SOURCE UNAVAILABLE: no metrics store in this platform."
        with con:
            q = "SELECT component, metric, COUNT(*), MIN(ts), MAX(ts) FROM metrics"
            params: tuple = ()
            if component:
                q += " WHERE component LIKE ?"
                params = (f"%{component}%",)
            rows = con.execute(q + " GROUP BY component, metric ORDER BY component, metric", params).fetchall()
        con.close()
        if not rows:
            return "No metrics found."
        return "component | metric | points | from | to\n" + "\n".join(" | ".join(map(str, r)) for r in rows)

    def _series(self, con, component: str, metric: str):
        return [(parse_ts(t), v) for t, v in con.execute(
            "SELECT ts, value FROM metrics WHERE component = ? AND metric = ? ORDER BY ts", (component, metric))]

    def get_series(self, component: str, metric: str, start: str | None = None, end: str | None = None,
                   now: datetime | None = None) -> str:
        con = self._conn()
        if not con:
            return "SOURCE UNAVAILABLE: no metrics store in this platform."
        series = self._series(con, component, metric)
        con.close()
        if not series:
            return f"No series for component={component!r} metric={metric!r}. Use list_metrics to see what exists."
        s, e = window(start, end, now or series[-1][0], 24)
        inside = [(t, v) for t, v in series if s <= t <= e]
        before = [v for t, v in series if t < s][-168:]  # up to one week of hourly baseline
        base = before or [v for _, v in series]
        mu = statistics.fmean(base)
        sd = statistics.pstdev(base) or (abs(mu) * 0.05 or 1.0)
        lines = [f"{component}.{metric}: baseline (before {fmt_ts(s)}) mean={mu:.3g} std={sd:.3g} n={len(base)}"]
        first_anom = None
        for t, v in inside:
            z = (v - mu) / sd
            flag = " <-- ANOMALY" if abs(z) >= 3 else ""
            if flag and first_anom is None:
                first_anom = t
            lines.append(f"{fmt_ts(t)} value={v:.4g} z={z:+.1f}{flag}")
        if first_anom:
            lines.insert(1, f"First anomalous point in window: {fmt_ts(first_anom)}")
        if len(lines) > 80:
            lines = lines[:2] + ["..."] + lines[-70:]
        return "\n".join(lines)

    def scan_anomalies(self, start: str | None = None, end: str | None = None, z_threshold: float = 3.0,
                       now: datetime | None = None) -> str:
        """Compare every series in [start, end] against its own earlier baseline."""
        con = self._conn()
        if not con:
            return "SOURCE UNAVAILABLE: no metrics store in this platform."
        pairs = con.execute("SELECT DISTINCT component, metric FROM metrics").fetchall()
        results = []
        for comp, met in pairs:
            series = self._series(con, comp, met)
            if not series:
                continue
            s, e = window(start, end, now or series[-1][0], 6)
            before = [v for t, v in series if t < s][-168:]
            inside = [(t, v) for t, v in series if s <= t <= e]
            if len(before) < 6 or not inside:
                continue
            mu, sd = statistics.fmean(before), statistics.pstdev(before)
            sd = sd or (abs(mu) * 0.05 or 1.0)
            worst = max(inside, key=lambda p: abs((p[1] - mu) / sd))
            z = (worst[1] - mu) / sd
            if abs(z) >= z_threshold:
                onset = next((t for t, v in inside if abs((v - mu) / sd) >= z_threshold), worst[0])
                results.append((abs(z), comp, met, mu, worst[1], z, onset))
        con.close()
        if not results:
            return "No metric deviates beyond the threshold in that window (all series within their normal range)."
        results.sort(reverse=True)
        lines = ["component | metric | baseline_mean | worst_value | z | onset"]
        for _, comp, met, mu, v, z, onset in results[:30]:
            lines.append(f"{comp} | {met} | {mu:.4g} | {v:.4g} | {z:+.1f} | {fmt_ts(onset)}")
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
class EventsConnector(Connector):
    """Audit logs, deployments and alerts: discrete, timestamped events."""

    name = "events"

    def _load_json(self, name: str) -> list[dict]:
        p = self.root / name
        if not p.exists():
            return []
        return json.loads(self._read_text(p))

    def audit(self, query: str = "", start: str | None = None, end: str | None = None, limit: int = 40,
              now: datetime | None = None) -> str:
        d = self.root / "audit"
        if not d.exists():
            return "SOURCE UNAVAILABLE: no audit logs in this platform."
        s, e = window(start, end, now, 72)
        terms = [t.lower() for t in query.split()] if query else []
        rows = []
        for f in sorted(d.glob("*.jsonl")):
            for r in _jsonl(f):
                ts = parse_ts(r.get("timestamp"))
                if ts and not (s <= ts <= e):
                    continue
                blob = json.dumps(r).lower()
                if terms and not any(t in blob for t in terms):
                    continue
                rows.append(r)
        rows.sort(key=lambda r: r.get("timestamp") or "")
        if not rows:
            return f"No audit events matched in {fmt_ts(s)}..{fmt_ts(e)}."
        return f"{len(rows)} audit events:\n" + "\n".join(
            f"[{r.get('timestamp')}] actor={r.get('actor')} action={r.get('action')} resource={r.get('resource')} "
            f"details={json.dumps(r.get('details', {}))}" for r in rows[-limit:])

    def deployments(self, start: str | None = None, end: str | None = None, component: str | None = None,
                    now: datetime | None = None) -> list[dict]:
        s, e = window(start, end, now, 72)
        out = []
        for r in self._load_json("deployments.json"):
            ts = parse_ts(r.get("timestamp"))
            if ts and s <= ts <= e and (not component or component.lower() in str(r.get("component", "")).lower()):
                out.append(r)
        return out

    def alerts(self, start: str | None = None, end: str | None = None, component: str | None = None,
               now: datetime | None = None) -> str:
        data = self._load_json("alerts.json")
        if not data and not (self.root / "alerts.json").exists():
            return "SOURCE UNAVAILABLE: no alert history in this platform."
        s, e = window(start, end, now, 72)
        rows = [r for r in data
                if (not parse_ts(r.get("timestamp")) or s <= parse_ts(r.get("timestamp")) <= e)
                and (not component or component.lower() in str(r.get("component", "")).lower())]
        if not rows:
            return "No alerts in that window."
        return "\n".join(f"[{r.get('timestamp')}] {r.get('state', 'firing')} {r.get('name')} on {r.get('component')}: "
                         f"value={r.get('value')} threshold={r.get('threshold')} {r.get('message', '')}" for r in rows)


# --------------------------------------------------------------------------- #
class GitConnector(Connector):
    """Read-only git access. Only allow-listed subcommands; no flags from the model."""

    name = "git"
    ALLOWED = {"log", "show", "ls-tree", "rev-parse"}

    @property
    def repo(self) -> Path:
        return self.root / "repo"

    def _git(self, *args: str) -> str:
        if not (self.repo / ".git").exists():
            return "SOURCE UNAVAILABLE: no git repository in this platform."
        if args[0] not in self.ALLOWED:
            raise ReadOnlyViolation(f"git {args[0]} is not a read-only command")
        env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_PAGER": "cat"}
        res = subprocess.run(["git", "--no-pager", "-C", str(self.repo), *args], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", env=env, timeout=30)
        return res.stdout if res.returncode == 0 else f"git error: {res.stderr.strip()}"

    @staticmethod
    def _clean_ref(ref: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9_./~^\-]{1,80}", ref or "") or ref.startswith("-"):
            raise ValueError(f"invalid git ref: {ref!r}")
        return ref

    @staticmethod
    def _clean_path(path: str) -> str:
        path = (path or "").strip().lstrip("/")
        if ".." in Path(path).parts or path.startswith("-"):
            raise ReadOnlyViolation("path escapes the repository")
        return path

    def commits(self, since: str | None = None, until: str | None = None, path: str | None = None, limit: int = 30) -> str:
        args = ["log", f"-n{int(limit)}", "--date=iso-strict", "--pretty=format:%h | %ad | %an | %s", "--stat=120"]
        if since:
            args.append(f"--since={fmt_ts(parse_ts(since))}")
        if until:
            args.append(f"--until={fmt_ts(parse_ts(until))}")
        if path:
            args += ["--", self._clean_path(path)]
        out = self._git(*args)
        return out.strip() or "No commits matched."

    def commit_records(self, since: datetime, until: datetime) -> list[dict]:
        out = self._git("log", "--date=iso-strict", "--pretty=format:%h\x1f%ad\x1f%an\x1f%s",
                        f"--since={fmt_ts(since)}", f"--until={fmt_ts(until)}")
        if out.startswith("SOURCE UNAVAILABLE") or out.startswith("git error"):
            return []
        rows = []
        for line in out.splitlines():
            parts = line.split("\x1f")
            if len(parts) == 4:
                rows.append({"sha": parts[0], "timestamp": parts[1], "author": parts[2], "subject": parts[3]})
        return rows

    def show(self, ref: str) -> str:
        return self._git("show", "--date=iso-strict", "--stat", "--patch", self._clean_ref(ref))

    def read_file(self, path: str, ref: str = "HEAD") -> str:
        path = self._clean_path(path)
        return self._git("show", f"{self._clean_ref(ref)}:{path}")

    def list_files(self, path: str = "", ref: str = "HEAD") -> str:
        args = ["ls-tree", "-r", "--name-only", self._clean_ref(ref)]
        if path:
            args += ["--", self._clean_path(path)]
        return self._git(*args)


# --------------------------------------------------------------------------- #
class LineageConnector(Connector):
    name = "lineage"

    def _graph(self) -> dict[str, dict]:
        p = self.root / "components.yaml"
        if not p.exists():
            return {}
        data = yaml.safe_load(self._read_text(p)) or {}
        return {c["name"]: c for c in data.get("components", [])}

    def list_components(self) -> str:
        g = self._graph()
        if not g:
            return "SOURCE UNAVAILABLE: no component/lineage catalogue in this platform."
        return "\n".join(f"{n} [{c.get('type')}] owner={c.get('owner')} upstream={c.get('upstream', [])} "
                         f"- {c.get('description', '')}" for n, c in g.items())

    def dependencies(self, component: str, direction: str = "both", depth: int = 3) -> str:
        g = self._graph()
        if not g:
            return "SOURCE UNAVAILABLE: no lineage in this platform."
        if component not in g:
            matches = [n for n in g if component.lower() in n.lower()]
            if len(matches) != 1:
                return f"Unknown component {component!r}. Known: {', '.join(g)}"
            component = matches[0]
        down = defaultdict(list)
        for n, c in g.items():
            for u in c.get("upstream", []):
                down[u].append(n)

        def walk(start, nxt):
            seen, frontier, out = {start}, [(start, 0)], []
            while frontier:
                node, d = frontier.pop(0)
                if d >= depth:
                    continue
                for m in nxt(node):
                    if m not in seen:
                        seen.add(m)
                        out.append((d + 1, m))
                        frontier.append((m, d + 1))
            return out

        lines = [f"{component} [{g[component].get('type')}] owner={g[component].get('owner')}"]
        if direction in ("upstream", "both"):
            ups = walk(component, lambda n: g.get(n, {}).get("upstream", []))
            lines.append("Upstream (depends on): " + (", ".join(f"{m}(hop {d})" for d, m in ups) or "none"))
        if direction in ("downstream", "both"):
            dns = walk(component, lambda n: down.get(n, []))
            lines.append("Downstream (impacted if this fails): " + (", ".join(f"{m}(hop {d})" for d, m in dns) or "none"))
        return "\n".join(lines)


# --------------------------------------------------------------------------- #
class KnowledgeConnector(Connector):
    """Past incidents, postmortems, runbooks and data contracts, with BM25 search."""

    name = "knowledge"

    def _docs(self) -> dict[str, str]:
        docs = {}
        for sub in ("kb", "contracts"):
            d = self.root / sub
            if d.exists():
                for f in sorted(d.iterdir()):
                    if f.is_file():
                        docs[f"{sub}/{f.name}"] = self._read_text(f)
        return docs

    def search(self, query: str, k: int = 4) -> str:
        docs = self._docs()
        if not docs:
            return "SOURCE UNAVAILABLE: no knowledge base in this platform."
        tok = lambda s: re.findall(r"[a-z0-9_]+", s.lower())
        corpus = {n: tok(t) for n, t in docs.items()}
        avgdl = sum(len(v) for v in corpus.values()) / len(corpus)
        df = Counter(w for v in corpus.values() for w in set(v))
        N = len(corpus)
        scores = []
        for n, words in corpus.items():
            tf = Counter(words)
            sc = 0.0
            for q in set(tok(query)):
                if q not in tf:
                    continue
                idf = math.log(1 + (N - df[q] + 0.5) / (df[q] + 0.5))
                sc += idf * tf[q] * 2.2 / (tf[q] + 1.2 * (0.25 + 0.75 * len(words) / avgdl))
            scores.append((sc, n))
        scores.sort(reverse=True)
        hits = [(s, n) for s, n in scores[:k] if s > 0]
        if not hits:
            return "No relevant documents."
        out = []
        for s, n in hits:
            text = docs[n]
            out.append(f"--- {n} (score {s:.2f})\n{text[:900]}{' ...' if len(text) > 900 else ''}")
        return "\n".join(out)

    def read(self, name: str) -> str:
        p = self._safe_path(name)
        if not p.exists() or not p.is_file():
            return f"No such document: {name}. Use search_knowledge_base first."
        return self._read_text(p)
