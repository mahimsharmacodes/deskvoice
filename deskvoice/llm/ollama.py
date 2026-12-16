"""Ollama: free models running on your own machine (https://ollama.com)."""

from __future__ import annotations

import httpx

from .base import Message, ProviderError, RateLimited, retry_after_seconds


class OllamaLLM:
    def __init__(self, name: str, model: str, base_url: str = "http://localhost:11434",
                 vision: bool = False, timeout: float = 180.0):
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.supports_images = vision
        self.timeout = timeout

    def chat(self, messages: list[Message], json_mode: bool = False) -> str:
        payload = {
            "model": self.model,
            "stream": False,
            "messages": [self._message(m) for m in messages],
            "options": {"temperature": 0.2},
        }
        if json_mode:
            payload["format"] = "json"
        try:
            r = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout)
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: cannot reach Ollama at {self.base_url} ({e})") from e
        if r.status_code == 429:
            raise RateLimited(f"{self.name}: busy", retry_after_seconds(r.headers))
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: HTTP {r.status_code}: {r.text[:300]}")
        return r.json()["message"]["content"]

    def _message(self, m: Message) -> dict:
        out = {"role": m.role, "content": m.content}
        if m.images and self.supports_images:
            out["images"] = m.images
        return out

    def list_models(self) -> list[str]:
        r = httpx.get(f"{self.base_url}/api/tags", timeout=10)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
