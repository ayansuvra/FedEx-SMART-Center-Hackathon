"""Build incident bundles from scenarios.

    python -m platform_sim.inject all            # every scenario -> incidents/<name>/
    python -m platform_sim.inject iam_role_removed

Ground truth goes to eval/ground_truth/, outside the bundle the agent reads.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .builder import PlatformBuilder
from .scenarios.catalog import SCENARIOS

ROOT = Path(__file__).resolve().parent.parent


def build(name: str, out_root: Path = ROOT / "incidents", gt_root: Path = ROOT / "eval" / "ground_truth") -> Path:
    fn, truth = SCENARIOS[name]
    b = PlatformBuilder(name)
    fn(b)
    path = b.build(out_root / name)
    gt_root.mkdir(parents=True, exist_ok=True)
    (gt_root / f"{name}.json").write_text(json.dumps({"scenario": name, **truth}, indent=2), encoding="utf-8")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", help="scenario name or 'all'", choices=["all", *SCENARIOS])
    ap.add_argument("--out", default=str(ROOT / "incidents"))
    a = ap.parse_args()
    names = list(SCENARIOS) if a.scenario == "all" else [a.scenario]
    for n in names:
        print("built", build(n, Path(a.out)))


if __name__ == "__main__":
    main()
