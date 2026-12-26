"""Configuration, prompt loading and the model factory."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

HERE = Path(__file__).parent


@dataclass
class Settings:
    raw: dict
    prompts: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        try:
            from dotenv import load_dotenv
            load_dotenv(HERE.parent / ".env")
        except ImportError:
            pass
        raw = yaml.safe_load(open(path or HERE / "config.yaml", encoding="utf-8"))
        # environment overrides, so a model can be swapped without editing the file
        for role in ("investigator", "reasoner"):
            env = os.getenv(f"IIA_{role.upper()}_MODEL")
            if env:
                raw["models"][role] = env
        if os.getenv("IIA_LEVEL"):
            raw["level"] = int(os.environ["IIA_LEVEL"])
        prompts = {p.stem: p.read_text(encoding="utf-8") for p in sorted((HERE / "prompts").glob("*.md"))}
        return cls(raw=raw, prompts=prompts)

    @property
    def models(self) -> dict:
        return self.raw["models"]

    @property
    def budgets(self) -> dict:
        return self.raw["budgets"]

    @property
    def level(self) -> int:
        return int(self.raw.get("level", 2))

    def taxonomy_text(self) -> str:
        return "\n".join(f"  - {t['id']}: {t['name']}" + (f" ({t['description']})" if t.get("description") else "")
                         for t in self.raw["taxonomy"])

    def domain_ids(self) -> set[str]:
        return {t["id"] for t in self.raw["taxonomy"]}

    def prompt(self, name: str) -> str:
        text = self.prompts[name]
        return text.replace("{taxonomy}", self.taxonomy_text()).replace("{severity_guide}", self.raw["severity_guide"])

    def fingerprint(self) -> dict:
        """Everything needed to reproduce a run (rule R9)."""
        return {
            "models": self.models,
            "budgets": self.budgets,
            "level": self.level,
            "prompt_sha256": {k: hashlib.sha256(v.encode()).hexdigest()[:16] for k, v in self.prompts.items()},
            "taxonomy": [t["id"] for t in self.raw["taxonomy"]],
        }


def make_llm(settings: Settings, role: str, model: str | None = None):
    """Gemini chat model for a role ('investigator' or 'reasoner'), or an explicit model name."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Set GOOGLE_API_KEY (or GEMINI_API_KEY) in .env. See .env.example.")
    m = settings.models
    extra = {"thinking_config": {"thinking_level": m["thinking_level"]}} if m.get("thinking_level") else {}
    return ChatGoogleGenerativeAI(
        model=model or m[role],
        temperature=m.get("temperature", 0.0),
        seed=m.get("seed"),
        max_retries=m.get("max_retries", 3),
        timeout=m.get("timeout_s", 180),
        google_api_key=key,
        **extra,
    )


TRANSIENT_MARKERS = ("429", "503", "504", "404", "RESOURCE_EXHAUSTED", "UNAVAILABLE", "DEADLINE", "NOT_FOUND",
                     "no longer available", "high demand")


def is_model_unavailable(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}"
    return any(m in text for m in TRANSIENT_MARKERS)
