"""Rule R3: no hard-coding to known incidents. The agent's code and prompts must not
mention scenario names or scenario-specific facts."""
from pathlib import Path

from platform_sim.scenarios.catalog import SCENARIOS

AGENT = Path(__file__).resolve().parent.parent / "agent"
SPECIFIC = ["weight_kg", "is_latest", "los_angeles", "max_workers", "sa-composer", "geo-vendor", "40000",
            "invalid_grant", "dataeditor", "destination_postcode", "asia-south1", "acme", "shipments_hourly"]


def test_agent_has_no_scenario_knowledge():
    text = "\n".join(p.read_text(encoding="utf-8").lower() for p in AGENT.rglob("*")
                     if p.is_file() and p.suffix in (".py", ".md", ".yaml"))
    for term in list(SCENARIOS) + SPECIFIC:
        assert term.lower() not in text, f"agent mentions scenario-specific term {term!r}"
