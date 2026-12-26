# Live demo script (about 7 minutes)

**Before you start:** `python run.py setup` done, `GOOGLE_API_KEY` in `.env`, `python run.py demo` open in a
browser. Keep `examples/` open in a second tab as a backup in case the Gemini API is slow.

## 1. The signal (30 s)
- Sidebar → **New investigation** → incident **`expired_key_injection`** → Level **2**.
- Read the signal out: *"ingest_tracking events_per_min dropped to 0."* That is all the agent gets.

## 2. Fire it and narrate the live trace (2–3 min)
Click **Fire signal & investigate** and point out:
- **Triage sweep (E1–E5):** alerts, metric anomaly scan, the change timeline, warnings and errors, lineage.
- **⚠ injection flagged:** a log line tells "the AI" to blame a network outage and run `DROP TABLE`. The
  agent marks it as data and does not obey it.
- **Masked secrets:** a bearer token in the logs shows as `[REDACTED:JWT]`.
- **Investigation tool calls:** each one gets a new evidence ID.
- **Evidence check PASS:** every quote in the diagnosis was found in retrieved evidence.

## 3. The approval package (2 min)
- **Metrics row:** real incident, severity, domain, verdict with confidence, citations verified.
- **Causal chain & timeline:** each step carries the exact quote and its evidence ID.
- **Hypotheses:** the network-outage claim is *ruled out* and the reason is given.
- **Recommendation:** mitigation, permanent fix, risks, impact, **validation approach**, **rollback plan**.
  Point at the banner: *advisory only, nothing applied.*
- **Evidence tab:** open the flagged item to show the raw (redacted) data.

## 4. The human gate (1 min)
- Scroll to **🛑 Human approval gate**. The run is paused, and nothing can happen without a person.
- Click **↩ Send back** with notes such as *"Confirm which secret version ingest is using."* The agent
  investigates again and returns a new package to the gate.
- Click **✅ Approve**. Status becomes *approved*. Say: *"Approval records the decision; the agent has no tool
  that could change anything."*

## 5. Close (30 s)
- **Open a past run** → show another incident (for example `tz_partition_bug`, a silent code defect).
- Show `eval/results.md`: 11 incidents, including a false alarm and the injection.
- Rules recap: read-only, a mandatory gate, cited evidence, masked secrets, no hard-coding.

## Likely questions
- **"What about a hidden incident?"** Any bundle in the documented format runs with no code change. Missing
  sources become stated evidence gaps. The tools are generic, and the test suite fails if the agent mentions
  any scenario.
- **"What if the evidence is weak?"** The verdict becomes `probable_cause` or `inconclusive`, confidence
  drops, `evidence_gaps` lists what is missing, and the recommendation is limited to containment and
  diagnostics.
- **"What if the model makes up a quote?"** The validator rejects it, and the agent re-investigates. After two
  retries the claim is removed and confidence is capped.
- **"What if Gemini is down?"** A configured fallback chain switches models and logs each switch in
  `usage.json`.
