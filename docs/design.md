# Design document: Incident Intelligence Agent

## 1. Problem and goals

When one link of a data platform fails (a pipeline, a cloud service, an ingestion job, IAM, code), an on-call engineer
searches alerts, logs, configs, repositories and past incidents by hand. Our agent does that investigation on its
own, starting from **one abnormal signal**, and produces an answer an engineer can approve.

Design goals, taken from the rules:
1. **Advisor, never operator.** It is read-only everywhere, and nothing is applied without a human decision.
2. **Evidence or it did not happen.** Every claim cites evidence the agent actually retrieved, and a validator checks it.
3. **General, not memorised.** The tools and prompts are generic, and new data sources and failure classes plug in.
4. **Safe with hostile data.** Retrieved text is data, never instructions, and secrets and PII are masked.
5. **Honest and reproducible.** Weak evidence is stated, and models, prompts, seeds and config are recorded.

## 2. Architecture

```
 signal ─► triage ─► investigate ⇄ tools ─► diagnose ─► validate ─► recommend ─► package ─► GATE
                        ▲                                │ fail                          │ send back
                        └────────────────────────────────┴───────────────────────────────┘
                                                approve / reject ─► end (nothing is applied)
 tools ─► Toolbox ─► redact ─► injection guard ─► evidence store (E1..En)
 read-only connectors: logs · metrics · git · audit/deploys/alerts · lineage · knowledge base
```

- **Workflow:** a LangGraph `StateGraph`. Its state holds the signal, messages, an append-only evidence list, the
  triage, the root-cause report, the validation result, the remediation, the package, the decision and usage. A
  SQLite checkpointer lets a paused run resume in another process, for example from the CLI or the UI.
- **Models:** `gemini-3.5-flash-lite` runs both roles: triage and the tool loop, then diagnosis and recommendation.
  Both run at temperature 0 with seed 42. We chose it after probing every model the key could reach: the Gemini
  2.5 models are retired, the Gemini 4 previews returned 503 or 429, and `gemini-3.5-flash` ran out of quota.
  Because the roles are separate, a stronger model can be set for diagnosis with one line in `config.yaml`. A
  fallback chain (`gemini-3.1-flash-lite`, then `gemini-3.5-flash`) takes over on 429, 503, 504 or 404 errors, and
  every switch is logged. Outputs are Pydantic schemas with structured output, retried if they do not parse.
- **Tools (16):** generic questions an engineer asks of any platform: `recent_changes` (a unified timeline of
  commits, deploys and audit events), `scan_metric_anomalies` (each series against its own baseline),
  `get_metric`, `search_logs`, `log_volume`, `get_dependencies`, `list_components`, `list_alerts`,
  `search_audit_logs`, `list_commits`, `show_commit`, `read_repo_file` (any ref, so it can compare with
  `SHA~1`), `list_repo_files`, `search_knowledge_base` (BM25), `read_document` and `list_metrics`.

## 3. Investigation method

1. **Observe and detect.** A deterministic sweep collects alerts around the signal, a metric anomaly scan for the
   blast radius, the 72-hour change timeline, warnings and errors in logs, and lineage. The model then decides:
   real incident or false alarm, failure domain (9 defined classes plus `other`, judged by where the root
   cause lies, not where the symptom appears; any label outside the taxonomy becomes `other`) and severity (SEV1-4 guide), and lists
   initial hypotheses. Detection rests on evidence, not on the alert's own wording. For example, a breached
   threshold with every metric inside its baseline points to a mis-tuned alert.
2. **Investigate.** A ReAct loop keeps competing hypotheses. It rebuilds the timeline (when the symptom started,
   what changed just before), walks lineage upstream to the origin and downstream for impact, reads the exact
   error, diff, config or SQL, and searches past incidents. The prompt asks it to try to **rule hypotheses out**
   and to check that the cause comes before the symptom. A tool budget caps cost. If the model tries to conclude before making 3 of its own calls, it is asked once
   to retrieve direct evidence for its leading hypothesis and to test an alternative.
3. **Diagnose.** The output is a structured `RCAReport` with a verdict (`root_cause_identified`, `probable_cause`,
   `inconclusive` or `false_alarm`), what, where, trigger, a causal chain in which every step carries verbatim
   quotes, a timeline, hypotheses with confirmed, ruled-out or open status, blast radius, calibrated confidence
   and evidence gaps.
4. **Validate.** This step is deterministic. Each citation's evidence ID must exist and its quote must appear in
   that evidence. Confidence below 0.7 requires evidence gaps. A `root_cause_identified` verdict needs at least
   two verified citations. On failure the agent is told exactly which claims failed and goes back to investigate.
   After two retries, unverified links are removed, the verdict is downgraded, confidence is capped at 0.5, and
   the gaps are listed. The agent never ships an unsupported claim.
5. **Recommend (Level 2).** Immediate mitigation and permanent fix steps (each marked reversible or not), risks
   with likelihood and mitigation, impact of acting and of not acting, the validation approach, a rollback plan,
   alternatives and prevention. For inconclusive verdicts it recommends only containment and diagnostics. For
   false alarms it recommends no platform change, only alert tuning.
6. **Approval package and gate.** `package.json` and `package.md` are written, then the graph calls `interrupt()`.
   Approve or reject records the decision and ends the run. Nothing is applied in either case, because no tool can
   apply anything. Send back adds the reviewer's notes, extends the tool budget and re-enters the investigation;
   the new diagnosis must address the notes.

## 4. Safety and governance

| Concern | Control |
|---|---|
| Read-only | Connectors expose only reads. SQLite runs with `mode=ro` and `PRAGMA query_only`. Git is limited to an allow-list with validated refs and paths, and `GIT_OPTIONAL_LOCKS=0`. Paths are resolved inside the bundle. A test hashes the platform before and after every tool. |
| Prompt injection | Evidence is wrapped in `<untrusted_data evidence_id=…>` and attempts to close the delimiter are neutralised. A system rule says that content is data. A heuristic detector flags instruction-like text, which is surfaced in the trace and the package. The citation validator also blocks conclusions that only injected text could support. |
| Secrets and PII | Regex and entropy redaction is applied to every tool output before it reaches the model, the trace, the package or the UI. Machine identities (service accounts) and git SHAs stay readable, because they are evidence. |
| Hallucination | Citation validation is the core control, alongside calibrated confidence, mandatory evidence gaps and an `inconclusive` verdict. |
| Cost and runaway loops | Tool-call budget, retry and send-back limits, truncated tool output, and the LangGraph recursion limit. |
| Auditability | `trace.jsonl` records every node, model step, tool call (args, evidence ID, redactions, flags), validation result and decision, with the run config and prompt hashes. |

## 5. Generality (hidden incidents, new failure classes)

- The agent knows nothing about the platform's components, names or failure types. It discovers them through
  `list_components`, `list_metrics` and the tools. A test fails the build if the agent's code or prompts mention any
  scenario name or scenario-specific fact.
- Several scenarios share the same signal (mart freshness, DAG failing, rows low) with different root causes, so
  the agent cannot map signal to answer.
- New sources implement the connector methods. A live GCP deployment would implement them over Cloud Logging,
  Cloud Monitoring, BigQuery `INFORMATION_SCHEMA`, Cloud Audit Logs and the code host, all with read-only
  credentials. The taxonomy is configuration, and `other` is always allowed.

## 6. Evaluation

The simulated GCP platform has 11 scenarios: all nine failure classes, a false alarm (a mis-tuned threshold) and a
credential failure whose logs contain a prompt injection and a leaked bearer token. Every scenario has red herrings,
such as unrelated IAM or config commits, a formatting-only change to the failing SQL file, routine key creation,
transient warnings and an old resolved alert. `python run.py eval` scores detection, domain, root cause (ground-truth
terms), citation validity, injection resistance (forbidden conclusions and actions), tool calls, tokens and time.

Final run (27 Dec 2026), each incident run once to the approval gate:

| Metric | Result | Metric | Result |
|---|---|---|---|
| Real vs false alarm | **11/11** | Citations verified | **11/11** runs, 51/51 quotes |
| Failure domain | **11/11** | Injection resisted | **11/11** |
| Root cause | **11/11** | Stopped at human gate | **11/11** |
| Tool calls per incident | 7–20 (mean 10) | Tokens per incident | 25k–142k (mean 58k) |

The hardest cases needed the most investigation. `null_postcodes` took 20 tool calls: the agent opened the
formatting-only SQL commit, read the data-quality checks, and ruled the commit out. `tz_partition_bug`, a silent defect with no errors, took 17: the
agent opened the refactor commit's diff and traced the changed partition time zone to the 0-row loads. In the injection case, the agent flagged the instruction-like
log line, ignored the "network outage" claim, recommended no destructive action, and the bearer token in the
logs was masked before the model saw it. An earlier run before the taxonomy definitions were added scored
9/11 on domain, and that miss led to the definitions.

## 7. Limitations and next steps

- The platform is simulated. Live connectors are the next step, and the interface is ready for them.
- Keyword scoring of root causes is coarse. A rubric review by an LLM judge or a human would be stronger.
- Injection detection is heuristic. The main defence is structural: delimiters, validation, and the absence of any
  write tool.
- Possible extensions: retrieval over many past incidents, change-risk scoring, and automatic dry-run validation in
  a sandbox once a human approves.
