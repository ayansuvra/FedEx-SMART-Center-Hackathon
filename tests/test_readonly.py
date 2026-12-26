"""Rule R1: the agent is read-only against every system it investigates."""
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from agent.connectors.base import ReadOnlyViolation, parse_ts
from agent.tools import Toolbox


def tree_hash(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file() and "index" not in p.name:  # git's index may be refreshed by stat; compare content files
            h.update(p.relative_to(root).as_posix().encode())
            h.update(p.read_bytes())
    return h.hexdigest()


def toolbox(bundle):
    sig = json.loads((bundle / "signal.json").read_text())
    return Toolbox(bundle / "platform", parse_ts(sig["fired_at"]))


def test_every_tool_leaves_the_platform_unchanged(bundles):
    bundle = bundles["tz_partition_bug"]
    before = tree_hash(bundle)
    tb = toolbox(bundle)
    calls = [("list_components", {}), ("get_dependencies", {"component": "eta_service"}),
             ("search_logs", {"query": "error"}), ("log_volume", {}), ("list_metrics", {}),
             ("get_metric", {"component": "bq_mart_shipments_daily", "metric": "rows_published"}),
             ("scan_metric_anomalies", {}), ("list_alerts", {}), ("recent_changes", {}),
             ("search_audit_logs", {"query": "iam"}), ("list_commits", {}), ("show_commit", {"ref": "HEAD"}),
             ("read_repo_file", {"path": "lib/timeutils.py", "ref": "HEAD~1"}), ("list_repo_files", {}),
             ("search_knowledge_base", {"query": "manifest late"}), ("read_document", {"name": "contracts/manifests.yaml"})]
    for i, (name, args) in enumerate(calls):
        ev, _ = tb.execute(name, args, f"E{i}")
        assert not ev.content.startswith(("Tool error", "Bad arguments")), (name, ev.content[:200])
    assert tree_hash(bundle) == before


def test_no_write_capability(bundles):
    tb = toolbox(bundles["tz_partition_bug"])
    con = tb.metrics._conn()
    with pytest.raises(sqlite3.OperationalError):
        con.execute("DELETE FROM metrics")
    with pytest.raises(ReadOnlyViolation):
        tb.git._git("commit", "-m", "x")
    with pytest.raises(ReadOnlyViolation):
        tb.kb.read("../signal.json")
    ev, _ = tb.execute("read_repo_file", {"path": "../../signal.json"}, "E1")
    assert ev.content.startswith("BLOCKED")
    ev, _ = tb.execute("show_commit", {"ref": "--output=/tmp/x"}, "E2")
    assert "invalid git ref" in ev.content
    # there is no tool whose name suggests a write
    names = {t.name for t in tb.tools}
    assert not any(w in n for n in names for w in ("write", "update", "delete", "apply", "run_", "exec", "create"))
