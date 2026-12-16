"""Settings: which models play which role, agent limits, voice options."""

from __future__ import annotations

import copy
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .agent import Settings
from .llm import Router
from .llm.gemini import GeminiLLM
from .llm.ollama import OllamaLLM
from .llm.openai_compat import OpenAICompatLLM

DEFAULT_PATH = Path.home() / ".deskvoice" / "config.toml"

DEFAULTS: dict = {
    "agent": {"max_steps": 40, "context_budget_tokens": 6000, "confirm_risky": True,
              "use_vision": False, "step_delay": 0.6},
    "voice": {"hotkey": "ctrl+alt+space", "whisper_model": "small",
              "translate_to_english": True, "speak": True},
    "providers": {
        "local": {"type": "ollama", "model": "qwen2.5:7b",
                  "base_url": "http://localhost:11434"},
    },
    "roles": {"planner": ["local"], "executor": ["local"], "summarizer": ["local"]},
}


@dataclass
class VoiceSettings:
    hotkey: str = "ctrl+alt+space"
    whisper_model: str = "small"
    translate_to_english: bool = True
    speak: bool = True


@dataclass
class Config:
    agent: Settings
    voice: VoiceSettings
    roles: dict[str, Router]
    skipped: list[str] = field(default_factory=list)
    source: str = "built-in defaults"


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict) and k not in ("providers", "roles"):
            out[k] = _merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def build_provider(name: str, spec: dict, env=os.environ):
    """Return (provider, None) or (None, reason it was skipped)."""
    kind = spec.get("type", "ollama")
    model = spec.get("model")
    if not model:
        return None, f"{name}: no 'model' set"
    key = None
    if spec.get("api_key_env"):
        key = env.get(spec["api_key_env"])
        if not key:
            return None, f"{name}: environment variable {spec['api_key_env']} is not set"
    vision = bool(spec.get("vision", False))
    if kind == "ollama":
        return OllamaLLM(name, model, spec.get("base_url", "http://localhost:11434"),
                         vision=vision), None
    if kind == "openai":
        if not spec.get("base_url"):
            return None, f"{name}: 'base_url' is required for type 'openai'"
        return OpenAICompatLLM(name, model, spec["base_url"], key, vision=vision), None
    if kind == "gemini":
        if not key:
            return None, f"{name}: Gemini needs 'api_key_env'"
        return GeminiLLM(name, model, key, vision=spec.get("vision", True)), None
    return None, f"{name}: unknown provider type {kind!r}"


def load_config(path: str | Path | None = None, env=os.environ, log=print) -> Config:
    data, source = DEFAULTS, "built-in defaults"
    candidate = Path(path) if path else DEFAULT_PATH
    if candidate.exists():
        with open(candidate, "rb") as f:
            data = _merge(DEFAULTS, tomllib.load(f))
        source = str(candidate)
    elif path:
        raise FileNotFoundError(f"config file not found: {candidate}")

    providers, skipped = {}, []
    for name, spec in data["providers"].items():
        provider, reason = build_provider(name, spec, env)
        if provider:
            providers[name] = provider
        else:
            skipped.append(reason)

    roles = {}
    for role in ("planner", "executor", "summarizer"):
        names = data["roles"].get(role) or data["roles"].get("executor") or []
        missing = [n for n in names if n not in data["providers"]]
        if missing:
            raise ValueError(f"role '{role}' uses unknown providers: {missing}")
        chain = [providers[n] for n in names if n in providers]
        if not chain:
            raise ValueError(f"role '{role}' has no usable provider. Skipped: {skipped}")
        roles[role] = Router(role, chain, log=log)

    a, v = data["agent"], data["voice"]
    return Config(
        agent=Settings(max_steps=int(a["max_steps"]),
                       context_budget_tokens=int(a["context_budget_tokens"]),
                       confirm_risky=bool(a["confirm_risky"]),
                       use_vision=bool(a["use_vision"]),
                       step_delay=float(a["step_delay"])),
        voice=VoiceSettings(hotkey=v["hotkey"], whisper_model=v["whisper_model"],
                            translate_to_english=bool(v["translate_to_english"]),
                            speak=bool(v["speak"])),
        roles=roles, skipped=skipped, source=source,
    )
