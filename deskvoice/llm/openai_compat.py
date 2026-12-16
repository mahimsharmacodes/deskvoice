"""Any OpenAI-compatible chat API: Groq, OpenRouter, Mistral, LM Studio, llama.cpp server..."""

from __future__ import annotations

import httpx

from .base import Message, ProviderError, RateLimited, retry_after_seconds


class OpenAICompatLLM:
    def __init__(self, name: str, model: str, base_url: str, api_key: str | None = None,
                 vision: bool = False, timeout: float = 120.0):
        self.name = name
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.supports_images = vision
        self.timeout = timeout

    def chat(self, messages: list[Message], json_mode: bool = False) -> str:
        payload = {
            "model": self.model,
            "messages": [self._message(m) for m in messages],
            "temperature": 0.2,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            r = httpx.post(f"{self.base_url}/chat/completions", json=payload,
                           headers=headers, timeout=self.timeout)
        except httpx.HTTPError as e:
            raise ProviderError(f"{self.name}: request failed ({e})") from e
        if r.status_code == 429:
            raise RateLimited(f"{self.name}: rate limited", retry_after_seconds(r.headers))
        if r.status_code >= 400:
            raise ProviderError(f"{self.name}: HTTP {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"] or ""

    def _message(self, m: Message) -> dict:
        if not (m.images and self.supports_images):
            return {"role": m.role, "content": m.content}
        parts = [{"type": "text", "text": m.content}]
        for img in m.images:
            parts.append({"type": "image_url",
                          "image_url": {"url": f"data:image/png;base64,{img}"}})
        return {"role": m.role, "content": parts}
