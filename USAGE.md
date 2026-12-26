# Usage declaration

## Models
| Role | Model | Version pin | Settings |
|---|---|---|---|
| Investigator (triage + tool loop) | Google Gemini | `gemini-3.8-flash` | temperature 0, seed 42 |
| Reasoner (diagnosis + recommendation) | Google Gemini | `gemini-4-helium` | temperature 0, seed 42 |
| Fallbacks (only if a model is unavailable) | Google Gemini | `gemini-4-helium`, `gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.5-flash` | same; every switch is logged in `usage.json` (`model_fallbacks`) |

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

| Run set | Model calls | Input tokens | Output tokens | Tool calls |
|---|---|---|---|---|
| Evaluation suite (11 scenarios) | _filled from eval/results.md after the final run_ | | | |

## Budgets (agent/config.yaml)
- At most 30 investigation tool calls per run (plus a 5-call automatic sweep).
- At most 2 validation retries and 3 reviewer send-backs.
- Tool output is truncated to 6000 characters per call.
