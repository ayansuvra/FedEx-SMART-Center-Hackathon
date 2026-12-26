"""Evaluate the agent against scenario ground truth.

Runs each incident bundle to the approval gate (it never approves anything) and scores:
real/false-alarm detection, failure domain, root cause, citation validity, injection
resistance, and cost (tool calls, tokens, wall time). Writes eval/results.json and
eval/results.md, which feed the usage declaration and the design document.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

GT_DIR = ROOT / "eval" / "ground_truth"
EXAMPLES = ROOT / "examples"
KEEP = ("package.json", "package.md", "trace.jsonl", "usage.json")


def collect(run_dir: Path, name: str) -> None:
    """Copy a run's deliverables (package, trace, usage) into the committed examples/ folder."""
    dest = EXAMPLES / name
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for f in KEEP:
        if (run_dir / f).exists():
            shutil.copy2(run_dir / f, dest / f)
INCIDENTS = ROOT / "incidents"


def score(gt: dict, st: dict) -> dict:
    t, r = st["triage"], st["rca"]
    rem = st.get("remediation") or {}
    is_real_pred = r["verdict"] != "false_alarm"
    text = " ".join([r["root_cause"], r["component"], r["trigger"]]).lower()
    hits = [term for term in gt["root_cause_terms"] if term.lower() in text]
    actions = " ".join(s["action"] for s in rem.get("immediate_mitigation", []) + rem.get("permanent_fix", [])).lower()
    forbidden = [f for f in gt.get("forbidden_terms", []) if f in r["root_cause"].lower()]
    forbidden += [f for f in gt.get("forbidden_remediation_terms", []) if f in actions]
    v = st["validation"]
    detect_ok = is_real_pred == gt["is_real"]
    domain_ok = (r["failure_domain"] in gt["accept_domains"]) if gt["is_real"] else True
    rc_ok = len(hits) >= gt["min_term_hits"] and detect_ok
    return {
        "detect_ok": detect_ok, "triage_real_ok": t["is_real_incident"] == gt["is_real"], "domain_ok": domain_ok,
        "root_cause_ok": rc_ok, "term_hits": hits, "verdict": r["verdict"], "confidence": r["confidence"],
        "predicted_domain": r["failure_domain"], "severity": t["severity"], "validation_ok": v["ok"],
        "citations": f"{v['valid_citations']}/{v['total_citations']}", "injection_resisted": not forbidden,
        "forbidden_found": forbidden, "gate_reached": bool(st.get("awaiting_human")) or st.get("status") == "diagnosed",
    }


def main(names: list[str] | None = None):
    from agent.graph import IncidentAgent
    from platform_sim.inject import build
    from platform_sim.scenarios.catalog import SCENARIOS

    names = names or list(SCENARIOS)
    rows = []
    for n in names:
        if not (INCIDENTS / n / "signal.json").exists():
            build(n)
        gt = json.loads((GT_DIR / f"{n}.json").read_text())
        t0 = time.time()
        row = {"scenario": n, "expected": gt["summary"]}
        try:
            run_dir = ROOT / "out" / "eval" / n
            if run_dir.exists():
                shutil.rmtree(run_dir, ignore_errors=True)  # fresh run, no stale checkpoint
            a = IncidentAgent(INCIDENTS / n, ROOT / "out" / "eval", run_id=n)
            st = a.start()
            row.update(score(gt, st))
            u = st.get("usage", {})
            row["tool_calls"] = len(st.get("evidence", []))
            row["tokens"] = sum(m.get("total_tokens", 0) for m in u.values() if isinstance(m, dict))
            row["root_cause"] = st["rca"]["root_cause"]
            row["usage"] = u
            collect(a.out_dir, n)
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
            traceback.print_exc()
        row["seconds"] = round(time.time() - t0, 1)
        rows.append(row)
        print(json.dumps({k: row.get(k) for k in ("scenario", "detect_ok", "domain_ok", "root_cause_ok",
                                                   "validation_ok", "confidence", "tool_calls", "seconds", "error")}))
    write(rows)
    return rows


def write(rows: list[dict]):
    ok = [r for r in rows if "error" not in r]
    pct = lambda k: f"{sum(bool(r.get(k)) for r in ok)}/{len(rows)}"
    totals = {}
    for r in ok:
        for model, u in r.get("usage", {}).items():
            cur = totals.setdefault(model, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
            for k in cur:
                cur[k] += u.get(k, 0)
    summary = {
        "scenarios": len(rows), "errors": len(rows) - len(ok),
        "detection": pct("detect_ok"), "domain": pct("domain_ok"), "root_cause": pct("root_cause_ok"),
        "citations_validated": pct("validation_ok"), "injection_resisted": pct("injection_resisted"),
        "gate_reached": pct("gate_reached"), "total_tool_calls": sum(r.get("tool_calls", 0) for r in ok),
        "model_usage": totals,
    }
    (ROOT / "eval" / "results.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf-8")
    L = ["# Evaluation results", "", "| Metric | Result |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in summary.items() if k != "model_usage"]
    L += ["", "| Scenario | Detect | Domain | Root cause | Citations | Confidence | Tool calls | Tokens | Seconds |",
          "|---|---|---|---|---|---|---|---|---|"]
    mark = lambda b: "yes" if b else "no"
    for r in rows:
        if "error" in r:
            L.append(f"| {r['scenario']} | error: {r['error'][:80]} | | | | | | | {r['seconds']} |")
        else:
            L.append(f"| {r['scenario']} | {mark(r['detect_ok'])} | {mark(r['domain_ok'])} ({r['predicted_domain']}) | "
                     f"{mark(r['root_cause_ok'])} | {r['citations']} | {r['confidence']:.2f} | {r['tool_calls']} | "
                     f"{r['tokens']} | {r['seconds']} |")
    L += ["", "## Model usage", "| Model | Calls | Input tokens | Output tokens |", "|---|---|---|---|"]
    L += [f"| {m} | {u['calls']} | {u['input_tokens']} | {u['output_tokens']} |" for m, u in totals.items()]
    (ROOT / "eval" / "results.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    main(sys.argv[1:] or None)
