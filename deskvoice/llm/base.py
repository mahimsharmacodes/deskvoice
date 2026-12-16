"""Common types for language-model providers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Message:
    role: str  # "system", "user" or "assistant"
    content: str
    images: list[str] = field(default_factory=list)  # base64-encoded PNGs


class ProviderError(Exception):
    """The provider failed in a way worth retrying on another provider."""


class RateLimited(ProviderError):
    """The provider refused because of a rate or usage limit."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class LLM(Protocol):
    name: str
    supports_images: bool

    def chat(self, messages: list[Message], json_mode: bool = False) -> str:
        """Return the model's reply text."""
        ...


def retry_after_seconds(headers) -> float | None:
    value = headers.get("retry-after") if headers else None
    if not value:
        return None
    try:
        return float(value)
    except ValueError:
        return None
