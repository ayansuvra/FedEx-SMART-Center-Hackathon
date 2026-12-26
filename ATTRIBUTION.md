# Attribution

All code in this repository was written during the hackathon (from 22 Dec 2026). It uses these open-source
libraries and one hosted model API. Each licence is compatible with this repository's use.

| Component | Use | Licence |
|---|---|---|
| [LangGraph](https://github.com/langchain-ai/langgraph) + langgraph-checkpoint-sqlite | Agent state machine, human-in-the-loop interrupt, checkpoints | MIT |
| [LangChain Core](https://github.com/langchain-ai/langchain) | Messages, tool schemas | MIT |
| [langchain-google-genai](https://github.com/langchain-ai/langchain-google) / [google-genai](https://github.com/googleapis/python-genai) | Gemini client | MIT / Apache-2.0 |
| [Pydantic](https://github.com/pydantic/pydantic) | Typed schemas for every artefact | MIT |
| [Streamlit](https://github.com/streamlit/streamlit) | Demo UI | Apache-2.0 |
| [pandas](https://github.com/pandas-dev/pandas) | Tables in the UI | BSD-3-Clause |
| [PyYAML](https://github.com/yaml/pyyaml) | Config, lineage | MIT |
| [python-dotenv](https://github.com/theskumar/python-dotenv) | Loads `.env` | BSD-3-Clause |
| [pytest](https://github.com/pytest-dev/pytest) | Tests | MIT |
| Google Gemini (`gemini-3.5-flash-lite`; fallbacks `gemini-3.1-flash-lite`, `gemini-3.5-flash`) via Gemini API | Reasoning model (public, hosted) | Google API Terms of Service |

The simulated platform (`platform_sim/`), its company, vendors, accounts and incidents are fictional. Secrets in it
are fake and exist only to test redaction.
