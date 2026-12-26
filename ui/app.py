"""Live demo: fire a signal, watch the agent investigate, review the approval package."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.render import package_markdown  # noqa: E402
from agent.schemas import ApprovalPackage  # noqa: E402
from agent.settings import Settings  # noqa: E402

st.set_page_config(page_title="Incident Intelligence Agent", layout="wide")
INCIDENTS, OUT = ROOT / "incidents", ROOT / "out"

# --------------------------------------------------------------------------- sidebar
settings = Settings.load()
st.sidebar.title("Incident Intelligence")
st.sidebar.caption("Advisor, never an operator: read-only, with a human approval gate.")
mode = st.sidebar.radio("Mode", ["New investigation", "Open a past run"])
level = st.sidebar.selectbox("Level", [2, 1], format_func=lambda x: {1: "1: detect + diagnose", 2: "2: + recommend + approval"}[x])
st.sidebar.markdown(f"**Models**  \ninvestigator `{settings.models['investigator']}`  \nreasoner `{settings.models['reasoner']}`  \n"
                    f"temperature {settings.models['temperature']}, seed {settings.models['seed']}")


def show_package(pkg: ApprovalPackage, out_dir: Path):
    r, t, v = pkg.rca, pkg.triage, pkg.validation
    c = st.columns(5)
    c[0].metric("Real incident", "yes" if t.is_real_incident else "no", f"{t.confidence:.0%} conf")
    c[1].metric("Severity", t.severity.value)
    c[2].metric("Domain", r.failure_domain)
    c[3].metric("Verdict", r.verdict.replace("_", " "), f"{r.confidence:.0%} conf")
    c[4].metric("Citations verified", f"{v.valid_citations}/{v.total_citations}", "PASS" if v.ok else "issues")
    st.info(f"**Root cause:** {r.root_cause}\n\n**Where:** {r.component}  ·  **Trigger:** {r.trigger}")
    tabs = st.tabs(["Causal chain & timeline", "Recommendation", "Evidence", "Reasoning trace", "Package (Markdown)", "Usage"])
    with tabs[0]:
        for i, s in enumerate(r.causal_chain, 1):
            st.markdown(f"**{i}. {s.step}**")
            for ci in s.citations:
                st.caption(f"{ci.evidence_id}: “{ci.quote}”")
        st.dataframe(pd.DataFrame([{"time": e.timestamp, "event": e.event, "evidence": ", ".join(e.evidence_ids)}
                                   for e in r.timeline]), width="stretch", hide_index=True)
        st.dataframe(pd.DataFrame([h.model_dump() for h in r.hypotheses]), width="stretch", hide_index=True)
        if r.evidence_gaps:
            st.warning("**Evidence gaps**\n\n" + "\n".join(f"- {g}" for g in r.evidence_gaps))
    with tabs[1]:
        if pkg.remediation:
            m = pkg.remediation
            st.markdown(f"**{m.summary}**  \n_Advisory only. Nothing has been applied._")
            a, b = st.columns(2)
            a.markdown("**Immediate mitigation**\n" + "\n".join(f"{x.order}. {x.action}" for x in m.immediate_mitigation))
            b.markdown("**Permanent fix**\n" + "\n".join(f"{x.order}. {x.action}" for x in m.permanent_fix))
            st.dataframe(pd.DataFrame([x.model_dump() for x in m.risks]), width="stretch", hide_index=True)
            st.markdown(f"**Impact:** {m.impact}")
            a, b = st.columns(2)
            a.markdown("**Validation approach**\n" + "\n".join(f"- {x}" for x in m.validation_approach))
            b.markdown("**Rollback plan**\n" + "\n".join(f"- {x}" for x in m.rollback_plan))
        else:
            st.caption("Level 1 run: no recommendation.")
    with tabs[2]:
        for e in pkg.evidence:
            label = f"{e.evidence_id} · {e.tool} {json.dumps(e.args)[:90]}"
            if e.injection_flags:
                label += "  ⚠ instruction-like text (treated as data)"
            with st.expander(label):
                st.code(e.content[:6000], language=None)
                st.caption(f"redactions: {e.redactions} · flags: {e.injection_flags}")
    with tabs[3]:
        tp = out_dir / "trace.jsonl"
        if tp.exists():
            rows = [json.loads(l) for l in tp.read_text(encoding="utf-8").splitlines()]
            st.dataframe(pd.DataFrame([{"ts": x["ts"], "kind": x["kind"], "node": x.get("node", ""),
                                        "detail": json.dumps({k: v for k, v in x.items() if k not in ("ts", "kind", "node")})[:300]}
                                       for x in rows]), width="stretch", hide_index=True)
    with tabs[4]:
        md = package_markdown(pkg)
        st.download_button("Download package.md", md, "package.md")
        st.download_button("Download package.json", pkg.model_dump_json(indent=2), "package.json")
        st.markdown(md)
    with tabs[5]:
        st.json(pkg.usage)
        st.json(pkg.run_config)


# --------------------------------------------------------------------------- past runs
if mode == "Open a past run":
    runs = sorted([p.parent for p in OUT.rglob("package.json")], key=lambda p: p.stat().st_mtime, reverse=True)
    if not runs:
        st.info("No runs yet.")
        st.stop()
    choice = st.sidebar.selectbox("Run", runs, format_func=lambda p: p.relative_to(OUT).as_posix())
    pkg = ApprovalPackage.model_validate_json((choice / "package.json").read_text(encoding="utf-8"))
    st.title(pkg.signal.title)
    st.caption(f"{pkg.package_id} · status **{pkg.status}**")
    show_package(pkg, choice)
    st.stop()

# --------------------------------------------------------------------------- new run
bundles = sorted(p.parent for p in INCIDENTS.glob("*/signal.json"))
if not bundles:
    st.error("No incident bundles. Run `python run.py setup` first.")
    st.stop()
bundle = st.sidebar.selectbox("Incident bundle", bundles, format_func=lambda p: p.name)
signal = json.loads((bundle / "signal.json").read_text(encoding="utf-8"))
st.title("Self-Healing Platform: Incident Intelligence Agent")
st.subheader(f"Signal: {signal['title']}")
st.json(signal, expanded=False)

if st.sidebar.button("Fire signal & investigate", type="primary"):
    from agent.graph import IncidentAgent
    settings.raw["level"] = level
    agent = IncidentAgent(bundle, OUT, settings)
    st.session_state["agent"] = agent
    live = st.status("Investigating…", expanded=True)

    def on_trace(rec):
        k = rec["kind"]
        if k == "tool_call":
            live.write(f"🔎 `{rec['evidence_id']}` **{rec['tool']}** {json.dumps(rec['args'])[:140]}"
                       + ("  ⚠ injection flagged" if rec.get("injection_flags") else ""))
        elif k == "llm_step" and rec.get("thought"):
            live.write(f"💭 {rec['thought'][:400]}")
        elif k == "node_end":
            live.write(f"✅ {rec['node']} done")
        elif k == "validation":
            live.write(f"🧾 evidence check: {'PASS' if rec['ok'] else 'FAIL'} ({rec['valid']}/{rec['total']})"
                       + ("" if rec["ok"] else " → re-investigating"))
        elif k == "package_ready":
            live.write("📦 approval package ready, waiting for a human")

    agent.tracer.listeners.append(on_trace)
    try:
        agent.start()
        live.update(label="Investigation complete", state="complete", expanded=False)
    except Exception as exc:
        live.update(label=f"Run failed: {exc}", state="error")
        st.exception(exc)

agent = st.session_state.get("agent")
if agent and (agent.out_dir / "package.json").exists():
    state = agent.state()
    pkg = ApprovalPackage.model_validate_json((agent.out_dir / "package.json").read_text(encoding="utf-8"))
    show_package(pkg, agent.out_dir)
    st.divider()
    if state.get("awaiting_human"):
        st.subheader("🛑 Human approval gate")
        st.caption("The agent has stopped. Nothing will be applied by the agent under any decision.")
        reviewer = st.text_input("Reviewer", "on-call engineer")
        notes = st.text_area("Notes (required for send back)")
        c = st.columns(3)
        for col, (label, dec) in zip(c, [("✅ Approve", "approve"), ("❌ Reject", "reject"), ("↩ Send back", "send_back")]):
            if col.button(label, width="stretch"):
                if dec == "send_back" and not notes.strip():
                    st.error("Add notes telling the agent what to look into.")
                else:
                    with st.spinner("Recording decision…" if dec != "send_back" else "Re-investigating…"):
                        agent.resume({"decision": dec, "reviewer": reviewer, "notes": notes})
                    st.rerun()
    else:
        st.success(f"Final status: **{state.get('status')}**. Outputs saved in `{agent.out_dir.relative_to(ROOT)}`.")
