"""Google Gemini API (has a free tier; needs an API key from Google AI Studio)."""

from __future__ import annotations

import httpx

from .base import Message, ProviderError, RateLimited, retry_after_seconds

API = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiLLM:
    def __init__(self, name: str, model: str, api_key: str, vision: bool = True,
                 timeout: float = 120.0):
        self.name = name
        self.model = model
        self.api_key = api_key
        self.supports_images = vision
        self.timeout = timeout

    def chat(self, messages: list[Message], json_mode: bool = False) -> str:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        contents = []
        for m in messages:
            if m.role == "system":
                continue
            parts: list[dict] = [{"text": m.content}]
            if m.images and self.supports_images:
                parts += [{"inline_data": {"mime_type": "image/png", "data": img}}
                          for img in m.images]
            contents.append({"role": "model" if m.role == "assistant" else "user",
                             "parts": parts})
        payload: dict = {"contents": contents, "generationConfig": {"temperature": 0.2}}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        try:
            r = httpx.post(f"{API}/{self.model}:generateContent", json=payload,
                           headers={"x-goog-api-key": self.api_key}, timeout=self.timeout)
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: request failed ({e})") from e
        if r.status_code == 429:
            raise RateLimited(f"{self.name}: rate limited", retry_after_seconds(r.headers))
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
        except (KeyError, IndexError) as e:
            raise ProviderError(f"{self.name}: empty or blocked reply: {str(data)[:300]}") from e
