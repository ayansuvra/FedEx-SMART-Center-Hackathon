import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="session")
def bundles(tmp_path_factory):
    from platform_sim.inject import build
    out = tmp_path_factory.mktemp("incidents")
    gt = tmp_path_factory.mktemp("gt")
    return {n: build(n, out, gt) for n in ["expired_key_injection", "tz_partition_bug"]}
