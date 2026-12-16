"""Try providers in order; when one hits a limit or is down, move to the next."""

from __future__ import annotations

import time

from .base import LLM, Message, ProviderError, RateLimited


class AllProvidersFailed(Exception):
    pass


class Router:
    """Looks like a single LLM, but falls back across a chain of providers.

    A provider that reports a rate limit is skipped until its cool-down ends,
    so a free tier that runs out simply hands work to the next model.
    """

    def __init__(self, role: str, chain: list[LLM], default_cooldown: float = 60.0,
                 clock=time.monotonic, log=print):
        if not chain:
            raise ValueError(f"role '{role}' has no usable providers")
        self.role = role
        self.chain = chain
        self.default_cooldown = default_cooldown
        self.clock = clock
        self.log = log
        self._cool_until: dict[str, float] = {}
        self.last_used: str | None = None

    @property
    def name(self) -> str:
        return f"{self.role}({' > '.join(p.name for p in self.chain)})"

    @property
    def supports_images(self) -> bool:
        return any(p.supports_images for p in self.chain)

    def chat(self, messages: list[Message], json_mode: bool = False) -> str:
        errors = []
        now = self.clock()
        for provider in self.chain:
            if self._cool_until.get(provider.name, 0) > now:
                errors.append(f"{provider.name}: cooling down")
                continue
            try:
                reply = provider.chat(messages, json_mode=json_mode)
            except RateLimited as e:
                wait = e.retry_after or self.default_cooldown
                self._cool_until[provider.name] = self.clock() + wait
                self.log(f"[{self.role}] {provider.name} hit its limit; "
                         f"switching to the next provider for {wait:.0f}s")
                errors.append(str(e))
                continue
            except ProviderError as e:
                self.log(f"[{self.role}] {provider.name} failed: {e}")
                errors.append(str(e))
                continue
            self.last_used = provider.name
            return reply
        raise AllProvidersFailed(f"every provider for '{self.role}' failed: " + "; ".join(errors))
