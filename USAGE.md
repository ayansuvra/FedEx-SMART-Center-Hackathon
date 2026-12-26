# Usage declaration

## Models
| Role | Model | Version pin | Settings |
|---|---|---|---|
| Investigator (triage + tool loop) | Google Gemini | `gemini-3.5-flash-lite` | temperature 0, seed 42 |
| Reasoner (diagnosis + recommendation) | Google Gemini | `gemini-3.5-flash-lite` | temperature 0, seed 42 |
| Fallbacks (only if a model is unavailable) | Google Gemini | `gemini-3.1-flash-lite`, then `gemini-3.5-flash` | same settings; every switch is logged in `usage.json` (`model_fallbacks`) |

The exact values used for every run are recorded in `run_config` inside each `package.json` and in the first line
of each `trace.jsonl`, together with the SHA-256 of every prompt file in `agent/prompts/`.

## External services
| Service | Purpose | Data sent |
|---|---|---|
| Gemini API (`generativelanguage.googleapis.com`) via `langchain-google-genai` | Model inference | Signal, redacted evidence, prompts. Secrets and PII are masked before sending. |

No other external service is called. The investigated platform is local and read-only.

## Token and tool-call totals
Per run: `out/<run_id>/usage.json` (tokens per model, number of calls, tool calls).
Across the evaluation suite: `python run.py eval` writes the totals to `eval/results.md` and `eval/results.json`.

| Run set | Model | Successful calls | Input tokens | Output tokens | Tool calls |
|---|---|---|---|---|---|
| Final evaluation, 11 incidents (27 Dec 2026) | `gemini-3.5-flash-lite` | 74 | 429,143 | 49,046 | 112 in total |
| | `gemini-3.1-flash-lite` (fallback) | 22 | 151,637 | 4,732 | |
| | **Total** | **96** | **580,780** | **53,778** | **112** |

During that run, the configured models of the time hit the key's quota or timed out 22 times (mostly
`gemini-3.5-flash`, 429 RESOURCE_EXHAUSTED). Those calls returned no tokens. The fallback chain handled every
one, and each is listed in the incident's `usage.json` under `model_fallbacks`. The configuration was then
updated to the models that actually produced the results. That works out to about 6.0k input and 0.56k output
tokens per model call, and about 58k tokens and 10 tool calls per incident.

## Budgets (agent/config.yaml)
- At most 30 investigation tool calls per run (plus a 5-call automatic sweep).
- At most 2 validation retries and 3 reviewer send-backs.
- Tool output is truncated to 6000 characters per call.
