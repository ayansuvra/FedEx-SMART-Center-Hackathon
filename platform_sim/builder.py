"""Builds an incident bundle: a simulated GCP data platform in a known state.

A scenario changes the healthy platform through this builder's API
(commits, metric effects, log lines, audit events, deployments, alerts, a signal).
The agent never sees the scenario or its ground truth, only the bundle.
"""
from __future__ import annotations

import json
import math
import os
import random
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import yaml

from . import base_repo

UTC = timezone.utc
DEFAULT_T0 = datetime(2026, 12, 20, 6, 15, tzinfo=UTC)

# (component, metric, baseline, daily amplitude fraction, noise fraction, integer?)
METRICS = [
    ("gcs_landing", "files_arrived", 1, 0, 0, True),
    ("gcs_landing", "manifest_rows", 6000, 0.35, 0.04, True),
    ("storage_transfer_manifests", "failed_runs", 0, 0, 0, True),
    ("ingest_tracking", "events_per_min", 900, 0.4, 0.05, True),
    ("ingest_tracking", "http_4xx_rate", 0.002, 0, 0.3, False),
    ("ingest_tracking", "http_5xx_rate", 0.001, 0, 0.3, False),
    ("shipment_events", "oldest_unacked_age_s", 20, 0.2, 0.2, False),
    ("shipment_events", "backlog_messages", 1500, 0.3, 0.15, True),
    ("dataflow_events_stream", "worker_count", 6, 0.3, 0.05, True),
    ("dataflow_events_stream", "system_lag_s", 15, 0.2, 0.2, False),
    ("composer_shipments_hourly", "task_failures", 0, 0, 0, True),
    ("composer_shipments_hourly", "dag_run_duration_min", 14, 0.1, 0.08, False),
    ("bq_staging_shipments", "rows_loaded", 6000, 0.35, 0.04, True),
    ("bq_staging_shipments", "null_rate_destination_postcode", 0.002, 0, 0.3, False),
    ("bq_mart_shipments_daily", "rows_published", 6000, 0.35, 0.04, True),
    ("bq_mart_shipments_daily", "freshness_min", 18, 0, 0.15, False),
    ("bq_mart_shipments_daily", "duplicate_rate", 0.0004, 0, 0.5, False),
    ("bigquery", "query_latency_p95_s", 4, 0.15, 0.1, False),
    ("bigquery", "job_error_rate", 0.001, 0, 0.4, False),
    ("geocoding_api", "success_rate", 0.995, 0, 0.002, False),
    ("geocoding_api", "http_429_rate", 0.001, 0, 0.5, False),
    ("eta_service", "error_rate", 0.004, 0, 0.25, False),
    ("eta_service", "p95_latency_ms", 180, 0.2, 0.08, False),
    ("finance_export", "runtime_min", 12, 0, 0.1, False),
]

TASKS = ["wait_for_manifest", "load_manifests", "transform_shipments", "enrich_geocode", "dq_checks", "publish_mart"]

Effect = Callable[[datetime, float, float], float]  # (ts, value, hours_since_start) -> value


class PlatformBuilder:
    def __init__(self, name: str, t0: datetime = DEFAULT_T0, seed: int | None = None):
        self.name = name
        self.T0 = t0
        self.rng = random.Random(seed if seed is not None else sum(map(ord, name)))
        self.files = dict(base_repo.FILES)
        self.commits: list[dict] = []
        self.effects: list[tuple[str, str, datetime, datetime | None, Effect]] = []
        self.logs: list[dict] = []
        self.audit_events: list[dict] = []
        self.deploys: list[dict] = []
        self.alert_list: list[dict] = []
        self.task_hooks: dict[str, Callable] = {}
        self.component_hooks: dict[str, Callable] = {}
        self.kb = dict(base_repo.KB)
        self.components = [dict(c) for c in base_repo.COMPONENTS]
        self.signal_data: dict | None = None
        self._commit("platform-bootstrap", "Initial platform import", None, 170, label="bootstrap", initial=True)
        for hrs, author, msg, path, fn in base_repo.BENIGN_COMMITS:
            self._commit(author, msg, {path: fn} if fn else {path: lambda s: s + "\n"}, hrs)
        self._baseline_events()

    # ------------------------------------------------------------------ #
    # helpers for scenarios
    # ------------------------------------------------------------------ #
    def at(self, hours_before: float = 0, minutes_before: float = 0) -> datetime:
        return self.T0 - timedelta(hours=hours_before, minutes=minutes_before)

    @staticmethod
    def iso(ts: datetime) -> str:
        return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _commit(self, author, message, changes, hours_before, label=None, initial=False):
        self.commits.append({"ts": self.at(hours_before), "author": author, "message": message,
                             "changes": changes, "label": label, "initial": initial})

    def commit(self, hours_before: float, author: str, message: str, changes: dict, label: str | None = None):
        """changes: {path: new_content | callable(old)->new | None (delete)}"""
        self._commit(author, message, changes, hours_before, label)

    def effect(self, component: str, metric: str, start: datetime, fn: Effect, end: datetime | None = None):
        self.effects.append((component, metric, start, end, fn))

    def log(self, ts: datetime, component: str, severity: str, message: str, **extra):
        self.logs.append({"timestamp": self.iso(ts), "component": component, "severity": severity,
                          "message": message, **extra})

    def repeat_log(self, start: datetime, end: datetime, every_min: int, component: str, severity: str,
                   message: str | Callable[[datetime], str], **extra):
        t = start
        while t <= end:
            self.log(t, component, severity, message(t) if callable(message) else message, **extra)
            t += timedelta(minutes=every_min + self.rng.choice([0, 0, 1, 2]))

    def audit(self, ts: datetime, actor: str, action: str, resource: str, **details):
        self.audit_events.append({"timestamp": self.iso(ts), "actor": actor, "action": action,
                                  "resource": resource, "details": details})

    def deploy(self, ts: datetime, component: str, version: str, commit_label: str, by: str, notes: str = ""):
        self.deploys.append({"timestamp": self.iso(ts), "component": component, "version": version,
                             "commit": f"@{commit_label}", "deployed_by": by, "notes": notes})

    def alert(self, ts: datetime, name: str, component: str, value, threshold, message: str = "", state: str = "firing"):
        self.alert_list.append({"timestamp": self.iso(ts), "name": name, "component": component, "state": state,
                                "value": value, "threshold": threshold, "message": message})

    def signal(self, **fields):
        self.signal_data = {"signal_id": f"SIG-{self.name}", "fired_at": self.iso(self.T0), **fields}

    # ------------------------------------------------------------------ #
    # healthy background
    # ------------------------------------------------------------------ #
    def _baseline_events(self):
        self.deploy(self.at(150), "composer_shipments_hourly", "v1.41.0", "bootstrap", "ci-deployer", "routine release")
        self.audit(self.at(100), "key-rotation-bot@acme-shipments-prod.iam.gserviceaccount.com",
                   "google.iam.admin.v1.CreateServiceAccountKey",
                   "sa-finance-export@acme-shipments-prod.iam.gserviceaccount.com", reason="90-day rotation")
        self.audit(self.at(30), "marco.l@acme-shipments.example", "google.cloud.bigquery.v2.DatasetService.PatchDataset",
                   "projects/acme-shipments-prod/datasets/mart", change="add READER group:analysts")
        self.alert(self.at(50), "finance_export_runtime", "finance_export", 31, 30, "runtime above 30 min", "resolved")
        self.log(self.at(26), "finance_export", "ERROR",
                 "Scheduled query finance_daily failed: Resources exceeded during query execution. Retrying.")
        self.log(self.at(25, 50), "finance_export", "INFO", "Scheduled query finance_daily succeeded on retry 1")

    def _seasonal(self, ts: datetime, amp: float) -> float:
        return 1 + amp * math.sin((ts.hour - 2) / 24 * 2 * math.pi)

    # ------------------------------------------------------------------ #
    # build
    # ------------------------------------------------------------------ #
    def build(self, out_dir: Path) -> Path:
        out = Path(out_dir)
        if out.exists():
            shutil.rmtree(out, onerror=_force_remove)
        plat = out / "platform"
        (plat / "logs").mkdir(parents=True)
        (plat / "audit").mkdir()
        (plat / "kb").mkdir()
        (plat / "contracts").mkdir()
        values = self._write_metrics(plat / "metrics.db")
        self._generate_logs(values)
        shas = self._write_repo(plat / "repo")
        by_comp: dict[str, list] = {}
        for r in sorted(self.logs, key=lambda r: r["timestamp"]):
            by_comp.setdefault(r["component"], []).append(r)
        for comp, rows in by_comp.items():
            with open(plat / "logs" / f"{comp}.jsonl", "w", encoding="utf-8") as fh:
                for r in rows:
                    fh.write(json.dumps(r) + "\n")
        with open(plat / "audit" / "admin_activity.jsonl", "w", encoding="utf-8") as fh:
            for r in sorted(self.audit_events, key=lambda r: r["timestamp"]):
                fh.write(json.dumps(r) + "\n")
        deploys = []
        for d in sorted(self.deploys, key=lambda d: d["timestamp"]):
            d = dict(d)
            d["commit"] = shas.get(d["commit"][1:], d["commit"])
            deploys.append(d)
        (plat / "deployments.json").write_text(json.dumps(deploys, indent=2), encoding="utf-8")
        (plat / "alerts.json").write_text(json.dumps(sorted(self.alert_list, key=lambda a: a["timestamp"]), indent=2),
                                          encoding="utf-8")
        for name, text in self.kb.items():
            (plat / name).write_text(text, encoding="utf-8")
        (plat / "components.yaml").write_text(yaml.safe_dump({"components": self.components}, sort_keys=False),
                                              encoding="utf-8")
        if not self.signal_data:
            raise ValueError(f"scenario {self.name} did not set a signal")
        (out / "signal.json").write_text(json.dumps(self.signal_data, indent=2), encoding="utf-8")
        return out

    def _write_metrics(self, path: Path) -> dict:
        con = sqlite3.connect(path)
        con.execute("CREATE TABLE metrics (ts TEXT, component TEXT, metric TEXT, value REAL)")
        con.execute("CREATE INDEX ix ON metrics(component, metric, ts)")
        start = (self.T0 - timedelta(days=7)).replace(minute=0, second=0)
        end = self.T0.replace(minute=0, second=0)
        values: dict[tuple, dict] = {}
        rows = []
        t = start
        while t <= end:
            for comp, met, base, amp, noise, is_int in METRICS:
                v = base * self._seasonal(t, amp) * (1 + self.rng.gauss(0, noise))
                for c, m, s, e, fn in self.effects:
                    if c == comp and m == met and t >= s and (e is None or t <= e):
                        v = fn(t, v, (t - s).total_seconds() / 3600)
                v = max(v, 0)
                v = round(v) if is_int else round(v, 5)
                values.setdefault((comp, met), {})[t] = v
                rows.append((self.iso(t), comp, met, v))
            t += timedelta(hours=1)
        con.executemany("INSERT INTO metrics VALUES (?,?,?,?)", rows)
        con.commit()
        con.close()
        return values

    def _generate_logs(self, values: dict):
        start = (self.T0 - timedelta(hours=48)).replace(minute=0, second=0)
        t = start
        while t <= self.T0:
            run = t + timedelta(minutes=5)
            if run <= self.T0:
                self._dag_run(run, values)
            hook_out = {comp: fn(t) for comp, fn in self.component_hooks.items()}
            for comp, lines in hook_out.items():
                for sev, msg, extra in lines or []:
                    self.log(t + timedelta(minutes=self.rng.randint(0, 50)), comp, sev, msg, **extra)
            v = lambda c, m: values[(c, m)].get(t, 0)
            if not hook_out.get("ingest_tracking"):
                self.log(t + timedelta(minutes=1), "ingest_tracking", "INFO",
                         f"Published {v('ingest_tracking', 'events_per_min') * 60} events to projects/acme-shipments-prod/topics/shipment-events")
            if not hook_out.get("dataflow_events_stream"):
                self.log(t + timedelta(minutes=2), "dataflow_events_stream", "INFO",
                         f"Processed elements: {v('ingest_tracking', 'events_per_min') * 60}; workers={v('dataflow_events_stream', 'worker_count')}; "
                         f"system_lag={v('dataflow_events_stream', 'system_lag_s'):.0f}s")
            if self.rng.random() < 0.12:
                self.log(t + timedelta(minutes=17), "ingest_tracking", "WARNING",
                         "urllib3 connection pool is full, discarding connection: api.carrier.example")
            if self.rng.random() < 0.08:
                self.log(t + timedelta(minutes=9), "composer_shipments_hourly", "WARNING",
                         "enrich_geocode: transient error ConnectionResetError, retry 1/3 succeeded")
            t += timedelta(hours=1)

    def _dag_run(self, run: datetime, values: dict):
        hour = run.replace(minute=0)
        rows = values[("bq_staging_shipments", "rows_loaded")].get(hour, 6000)
        manifest = f"manifests/manifest_{run.strftime('%Y%m%dT%H')}.csv"
        defaults = {
            "wait_for_manifest": [("INFO", f"Found gs://acme-landing/{manifest}", {})],
            "load_manifests": [("INFO", f"Load job completed: {rows} rows from gs://acme-landing/{manifest} into staging.manifests", {})],
            "transform_shipments": [("INFO", f"Query job transform_shipments completed: {rows} rows written to staging.shipments "
                                             f"(partition {run.strftime('%Y%m%d')})", {})],
            "enrich_geocode": [("INFO", f"Geocoded {rows} destination postcodes, success rate 99.{self.rng.randint(4, 9)}%", {})],
            "dq_checks": [("INFO", "All 3 data-quality assertions passed", {})],
            "publish_mart": [("INFO", f"MERGE into mart.shipments_daily affected {rows} rows", {})],
        }
        rid = f"scheduled__{run.strftime('%Y-%m-%dT%H:05:00+00:00')}"
        self.log(run, "composer_shipments_hourly", "INFO", f"DAG run shipments_hourly {rid} started")
        failed = False
        ts = run
        for task in TASKS:
            ts = ts + timedelta(minutes=1 + self.rng.randint(0, 2))
            if failed:
                self.log(ts, "composer_shipments_hourly", "WARNING", f"Task {task} skipped: upstream_failed",
                         task_id=task, run_id=rid)
                continue
            hook = self.task_hooks.get(task)
            res = hook(run) if hook else None
            status, lines = res if res else ("success", defaults[task])
            for sev, msg, extra in lines:
                self.log(ts, "composer_shipments_hourly", sev, f"{task}: {msg}", task_id=task, run_id=rid, **extra)
            if status == "failed":
                failed = True
        self.log(ts + timedelta(minutes=1), "composer_shipments_hourly", "ERROR" if failed else "INFO",
                 f"DAG run shipments_hourly {rid} {'failed' if failed else 'succeeded'}")

    def _write_repo(self, repo: Path) -> dict:
        repo.mkdir(parents=True)
        env_base = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1"}
        git = lambda *a, env=None: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True,
                                                  env=env or env_base, text=True)
        git("init", "-q", "-b", "main")
        git("config", "user.email", "ci@acme-shipments.example")
        git("config", "user.name", "ci")
        git("config", "core.autocrlf", "false")
        state = {}
        shas = {}
        for c in sorted(self.commits, key=lambda c: c["ts"]):
            if c["initial"]:
                state = dict(self.files)
            else:
                for path, change in (c["changes"] or {}).items():
                    if change is None:
                        state.pop(path, None)
                    elif callable(change):
                        state[path] = change(state.get(path, ""))
                    else:
                        state[path] = change
            for path in [p for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts]:
                rel = path.relative_to(repo).as_posix()
                if rel not in state:
                    path.unlink()
            for path, content in state.items():
                f = repo / path
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(content, encoding="utf-8", newline="\n")
            date = self.iso(c["ts"])
            env = {**env_base, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date,
                   "GIT_AUTHOR_NAME": c["author"], "GIT_COMMITTER_NAME": c["author"],
                   "GIT_AUTHOR_EMAIL": f"{c['author']}@acme-shipments.example",
                   "GIT_COMMITTER_EMAIL": f"{c['author']}@acme-shipments.example"}
            git("add", "-A", env=env)
            git("commit", "-q", "--allow-empty", "-m", c["message"], env=env)
            if c["label"]:
                shas[c["label"]] = git("rev-parse", "--short", "HEAD").stdout.strip()
        return shas


def _force_remove(func, path, _):
    os.chmod(path, 0o700)
    func(path)


# convenience effects -------------------------------------------------------
def set_to(value: float) -> Effect:
    return lambda t, v, h: value


def scale(factor: float) -> Effect:
    return lambda t, v, h: v * factor


def ramp(per_hour: float, start: float = 0.0) -> Effect:
    return lambda t, v, h: start + per_hour * (h + 1)
