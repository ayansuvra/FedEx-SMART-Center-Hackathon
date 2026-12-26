"""One entry point for everything.

    python run.py setup                       install dependencies, build the incident bundles, run tests
    python run.py demo                        launch the Streamlit demo UI
    python run.py investigate incidents/X     investigate one bundle in the terminal (asks for a decision at the gate)
    python run.py decide <run_id> approve|reject|send_back --reviewer me --notes "..."
    python run.py eval [scenario ...]         run the evaluation suite against ground truth
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"


def cmd_setup(_):
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-r", str(ROOT / "requirements.txt")])
    subprocess.check_call([sys.executable, "-m", "platform_sim.inject", "all"], cwd=ROOT)
    env_file = ROOT / ".env"
    if not env_file.exists():
        env_file.write_text((ROOT / ".env.example").read_text(), encoding="utf-8")
        print("Created .env from .env.example: put your GOOGLE_API_KEY in it.")
    subprocess.call([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)
    print("\nSetup complete. Next: python run.py demo")


def cmd_demo(_):
    subprocess.call([sys.executable, "-m", "streamlit", "run", str(ROOT / "ui" / "app.py")], cwd=ROOT)


def _print_update(update: dict):
    for node, val in update.items():
        if node == "__interrupt__":
            print("\n=== APPROVAL GATE: the agent has stopped and is waiting for a human decision ===")
            continue
        if not isinstance(val, dict):
            continue
        if node == "tools":
            for e in val.get("evidence", []):
                print(f"  [{e['evidence_id']}] {e['tool']}({json.dumps(e['args'])})"
                      + (f"  !! instruction-like text flagged" if e["injection_flags"] else ""))
        elif node == "triage":
            t = val["triage"]
            print(f"[triage] real={t['is_real_incident']} domain={t['failure_domain']} severity={t['severity']} "
                  f"conf={t['confidence']}")
        elif node == "diagnose":
            r = val["rca"]
            print(f"[diagnose] {r['verdict']} ({r['confidence']:.0%}): {r['root_cause']}")
        elif node == "validate":
            v = val.get("validation", {})
            print(f"[validate] ok={v.get('ok')} citations {v.get('valid_citations')}/{v.get('total_citations')}")
        else:
            print(f"[{node}]")


def _agent(bundle: Path, run_id: str | None = None):
    from agent.graph import IncidentAgent
    a = IncidentAgent(bundle, OUT, run_id=run_id)
    (a.out_dir / "run.json").write_text(json.dumps({"bundle": str(Path(bundle).resolve())}), encoding="utf-8")
    return a


def _gate_loop(a, st):
    while st.get("awaiting_human"):
        print(f"\nPackage: {a.out_dir / 'package.md'}")
        choice = input("Decision [approve/reject/send_back/later]: ").strip().lower()
        if choice in ("", "later"):
            print(f"Run paused. Resume later with: python run.py decide {a.run_id} <decision>")
            return
        notes = input("Notes: ").strip()
        st = a.resume({"decision": choice, "reviewer": input("Reviewer name: ").strip() or "cli", "notes": notes},
                      _print_update)
    print(f"\nFinal status: {st.get('status')}. Outputs in {a.out_dir}")


def cmd_investigate(args):
    a = _agent(Path(args.bundle))
    print(f"Run {a.run_id}: investigating {a.signal.title}")
    st = a.start(_print_update)
    if args.no_gate:
        print(f"Stopped at status {st.get('status')}; package at {a.out_dir / 'package.md'}")
        return
    _gate_loop(a, st)


def cmd_decide(args):
    meta = json.loads((OUT / args.run_id / "run.json").read_text())
    a = _agent(Path(meta["bundle"]), args.run_id)
    if not a.state().get("awaiting_human"):
        sys.exit(f"Run {args.run_id} is not waiting for a decision (status {a.state().get('status')}).")
    st = a.resume({"decision": args.decision, "reviewer": args.reviewer, "notes": args.notes}, _print_update)
    _gate_loop(a, st)


def cmd_eval(args):
    from eval.run_eval import main as run_eval
    run_eval(args.scenarios)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup").set_defaults(fn=cmd_setup)
    sub.add_parser("demo").set_defaults(fn=cmd_demo)
    p = sub.add_parser("investigate")
    p.add_argument("bundle")
    p.add_argument("--no-gate", action="store_true", help="stop at the gate without prompting")
    p.set_defaults(fn=cmd_investigate)
    p = sub.add_parser("decide")
    p.add_argument("run_id")
    p.add_argument("decision", choices=["approve", "reject", "send_back"])
    p.add_argument("--reviewer", default="cli")
    p.add_argument("--notes", default="")
    p.set_defaults(fn=cmd_decide)
    p = sub.add_parser("eval")
    p.add_argument("scenarios", nargs="*")
    p.set_defaults(fn=cmd_eval)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
