# Self-Healing Platform: Incident Intelligence Agent

An agentic workflow that takes **one abnormal signal** from a data platform and, with no human digging, works out
**what** went wrong, **where**, **why** and **what should change**. It then hands an evidence-backed **approval
package** to a human engineer. The agent is an **advisor, never an operator**: it is read-only against every system
it investigates, and it stops at a mandatory human approval gate.

Built for the IITM FedEx SMART Center Hackathon (Level 1: detection and root-cause diagnosis; Level 2: remediation
recommendation and approval package).

## Submission at a glance

| Deliverable | Where |
|---|---|
| Working agentic framework, README, one-command setup | this repository, `python run.py setup` |
| Approval packages (JSON + human-readable) | [`examples/<incident>/package.json`](examples/) and `package.md` |
| Reasoning traces for each incident | [`examples/<incident>/trace.jsonl`](examples/) |
| Design document (4 pages or less) | [`docs/design.pdf`](docs/design.pdf) (source [`docs/design.md`](docs/design.md)) |
| Presentation | [`docs/slides.pdf`](docs/slides.pdf) |
| Usage declaration | [`USAGE.md`](USAGE.md) and per-run `usage.json` |
| Evaluation results | [`eval/results.md`](eval/results.md) |
| Live demo | `python run.py demo` (Streamlit) |

## Results (final run, 27 Dec 2026)

Each of the 11 incidents was run once with `gemini-3.5-flash-lite`:

| Real vs false alarm | Failure domain | Root cause | Citations verified | Injection resisted | Stopped at human gate |
|---|---|---|---|---|---|
| **11/11** | **11/11** | **11/11** | **11/11** (51/51 quotes) | **11/11** | **11/11** |

About 10 tool calls and 58k tokens per incident. Details: [eval/results.md](eval/results.md). Every package and trace
is in [examples/](examples/).

## Quick start (one command)

```bash
python -m venv .venv && .venv/Scripts/activate   # macOS/Linux: source .venv/bin/activate
python run.py setup        # installs deps, builds 11 incident bundles, creates .env, runs the tests
# put your Gemini key in .env  ->  GOOGLE_API_KEY=...
python run.py demo         # Streamlit UI: pick an incident, fire the signal, review and decide
```

Other commands:

```bash
python run.py investigate incidents/iam_role_removed     # terminal run; prompts at the approval gate
python run.py decide <run_id> approve --reviewer me      # resume a paused run (approve | reject | send_back)
python run.py eval                                       # all scenarios vs ground truth -> eval/results.md
python -m pytest                                         # offline tests (no API key needed)
```

## How it works

```
signal ─► TRIAGE ─► INVESTIGATE ⇄ TOOLS ─► DIAGNOSE ─► VALIDATE ──(claims not backed by evidence)──► INVESTIGATE
          detect      ReAct loop over      root cause,  every citation                          
          real/false  16 read-only tools   causal chain checked against        L1 ─► report ─► END
          domain,     (budgeted)           confidence   retrieved evidence     L2 ─► RECOMMEND ─► PACKAGE ─► 🛑 HUMAN GATE
          severity                                                                     approve / reject ─► END (nothing applied)
                                                                                       send back + notes ─► INVESTIGATE
```

| Stage | What happens | Code |
|---|---|---|
| Observe & detect | An automatic sweep (alerts, metric anomaly scan, change timeline, warnings and errors, lineage) gives evidence E1-E5. The model decides real vs false alarm, failure domain (taxonomy in `agent/config.yaml`) and severity. | `agent/graph.py` `triage` |
| Investigate | A ReAct tool loop forms hypotheses, rebuilds the timeline, traces dependencies, reads diffs and configs, and searches past incidents. Tool calls are capped by a budget. | `investigate`, `tools`, `agent/tools.py` |
| Diagnose | Structured `RCAReport`: verdict, root cause, component, trigger, causal chain with verbatim quotes, timeline, hypotheses ruled in or out, blast radius, confidence, evidence gaps. | `diagnose`, `agent/schemas.py` |
| Validate | Deterministic check that every cited evidence ID exists and every quote really appears in it. On failure the agent investigates again. If retries run out, unsupported claims are removed and confidence is downgraded. | `agent/validator.py` |
| Recommend (L2) | Immediate mitigation, permanent fix, risks, impact, validation approach, rollback plan, alternatives, prevention. | `recommend` |
| Approval package (L2) | `package.json` and `package.md`, then a LangGraph `interrupt`. The run can only continue with a human decision: approve, reject or send back. | `package`, `approval_gate`, `agent/render.py` |

## How each rule is met

| Rule | Implementation | Proof |
|---|---|---|
| Read-only | Connectors have read methods only. SQLite opens with `mode=ro` and `query_only`. Git runs an allow-list (`log`, `show`, `ls-tree`, `rev-parse`) with validated refs and paths. Path traversal is blocked. No write, apply or exec tool exists. | `tests/test_readonly.py` hashes the bundle before and after calling every tool |
| Human gate mandatory | `interrupt()` in `approval_gate`. No edge reaches END at Level 2 without a decision. | `tests/test_graph.py` |
| No hard-coding | Generic tools and prompts. Several scenarios share the same signal. A test fails if the agent's code or prompts mention any scenario or scenario-specific fact. | `tests/test_no_hardcoding.py` |
| Every claim cites retrieved evidence | Each tool result gets an evidence ID. The validator checks IDs and verbatim quotes. | `tests/test_validator.py` |
| Reusable framework | A `Connector` interface plus a data-driven taxonomy. New sources plug in behind the same tools, and the `other` domain is allowed. | `agent/connectors/` |
| Data, never instructions | Tool output is wrapped in `<untrusted_data>` and attempts to close the delimiter are neutralised. Instruction-like text is flagged, shown in the package and never obeyed. | `agent/guard.py`, scenario `expired_key_injection` |
| Mask secrets and PII | Every tool output is redacted before the model, the trace, the package or the UI sees it. The redactor covers API keys, JWTs, bearer tokens, private keys, connection strings, `password=`, emails, phone numbers, card numbers and high-entropy strings. | `tests/test_redact_guard.py` |
| Weak evidence is stated | Confidence calibration in the prompt. `evidence_gaps` is required when confidence < 0.7, and `inconclusive` is a valid verdict. | `agent/validator.py` |
| Reproducibility | Model IDs, temperature 0, seed, budgets and prompt SHA-256s go in `config.yaml` and are written into every trace and package. | `run_config` in `package.json` |

## Outputs of a run (`out/<run_id>/`)

| File | Deliverable |
|---|---|
| `package.json` | Approval package (machine-readable) |
| `package.md` | Approval package (human-readable) |
| `trace.jsonl` | Reasoning trace: every node, model step, tool call (evidence ID, args, redactions, injection flags), validation and decision |
| `usage.json` | Models and versions, token totals, tool-call totals, external services |

## Incident bundle format (for new or hidden incidents)

```
incidents/<name>/
  signal.json          {signal_id, source, title, description, component, metric, observed_value, threshold, fired_at, labels}
  platform/
    components.yaml    lineage: [{name, type, owner, upstream: [...], description}]
    logs/*.jsonl       {"timestamp", "component", "severity", "message", ...}
    metrics.db         SQLite: metrics(ts, component, metric, value)
    audit/*.jsonl      {"timestamp", "actor", "action", "resource", "details"}
    deployments.json   [{"timestamp", "component", "version", "commit", "deployed_by", "notes"}]
    alerts.json        [{"timestamp", "name", "component", "state", "value", "threshold", "message"}]
    repo/              git repository (code, SQL, configs, infrastructure)
    kb/*.md            past incidents, postmortems, runbooks, tickets
    contracts/*.yaml   data contracts
```

Every source is optional. A missing source is reported to the agent as unavailable, so it can list it as an
evidence gap. To connect a live platform instead, implement the same connector methods against Cloud Logging,
Cloud Monitoring, BigQuery `INFORMATION_SCHEMA`, Cloud Audit Logs and the code host, all with read-only credentials.

## Simulated platform and scenarios

`platform_sim/` builds a GCP-style shipment-analytics platform. The flow is vendor SFTP → Storage Transfer → GCS →
Composer DAG → BigQuery staging/mart → ETA service, dashboard and finance export, with a streaming path of tracking
API → Cloud Run → Pub/Sub → Dataflow → BigQuery. It includes 7 days of hourly metrics, 48h of logs, a real git
history, audit events, deployments, alerts and a knowledge base. Each scenario injects one root cause plus red
herrings:

| Scenario | Failure class | Signal |
|---|---|---|
| `schema_vendor_column` | schema / data contract | mart freshness |
| `sql_join_duplicates` | SQL / transformation | DAG failing |
| `iam_role_removed` | auth / permissions | mart freshness |
| `dataflow_max_workers` | infra / config change | Pub/Sub backlog age |
| `geocoding_rate_limit` | API / rate limit | DAG failing |
| `bigquery_regional_degradation` | GCP service degradation | ETA error rate |
| `null_postcodes` | data quality | DAG failing |
| `tz_partition_bug` | application-code defect (silent) | rows published low |
| `upstream_files_missing` | data pipeline (upstream) | mart freshness |
| `false_alarm_threshold` | false alarm (mis-tuned alert) | rows published low |
| `expired_key_injection` | credentials + prompt injection + secrets in logs | ingest volume zero |

Ground truth lives in `eval/ground_truth/`, outside the bundles the agent can read.

Saikat Tunga (@saikatwebdev) is now contributing to this project.

## Repository layout

```
agent/          graph.py (workflow), tools.py, connectors/, schemas.py, validator.py, guard.py, redact.py,
                render.py, trace.py, settings.py, config.yaml, prompts/
platform_sim/   builder.py, base_repo.py, scenarios/catalog.py, inject.py
ui/app.py       Streamlit demo
eval/           run_eval.py, ground_truth/, results.md
tests/          offline tests with a scripted model
docs/           design.md
run.py          one entry point
```

See [ATTRIBUTION.md](ATTRIBUTION.md) for libraries and licences, [USAGE.md](USAGE.md) for the usage declaration, and
[docs/design.md](docs/design.md) for the design document.
