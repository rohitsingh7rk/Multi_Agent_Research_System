"""Configuration loaded at run time; no external services on import."""
import os
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Settings:
    mode: str
    provider: str
    model: str
    llm_key: str = field(default="", repr=False)
    tavily_key: str = field(default="", repr=False)

    @property
    def missing(self):
        missing = []
        if not self.llm_key:
            missing.append("GROQ_API_KEY" if self.provider == "groq" else "ANTHROPIC_API_KEY")
        if not self.tavily_key:
            missing.append("TAVILY_API_KEY")
        if not self.model:
            missing.append("GROQ_MODEL" if self.provider == "groq" else "ANTHROPIC_MODEL")
        return missing

    @property
    def effective_mode(self):
        return "demo" if self.mode == "demo" or (self.mode == "auto" and self.missing) else "live"


def load_settings():
    values = {**dotenv_values(ROOT / ".env"), **os.environ}

    def value(name, default=""):
        return str(values.get(name) or default).strip()

    def key(name):
        v = value(name)
        return "" if v.lower().startswith(("your_", "paste_", "replace_")) else v

    mode = value("RESEARCH_MODE", "auto").lower()
    provider = value("LLM_PROVIDER", "groq").lower()
    if mode not in {"auto", "demo", "live"}:
        raise ValueError("RESEARCH_MODE must be auto, demo or live.")
    if provider not in {"groq", "anthropic"}:
        raise ValueError("LLM_PROVIDER must be groq or anthropic.")
    return Settings(
        mode, provider,
        value("GROQ_MODEL", "openai/gpt-oss-120b") if provider == "groq" else value("ANTHROPIC_MODEL"),
        key("GROQ_API_KEY") if provider == "groq" else key("ANTHROPIC_API_KEY"),
        key("TAVILY_API_KEY"),
    )
