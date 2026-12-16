"""Test doubles: a scripted model, a recorded desktop and an OCR that reads a fake screen."""

from __future__ import annotations

import json
import threading

from PIL import Image

from deskvoice.llm import RateLimited


class ScriptedLLM:
    """Returns the given replies in order; records every request."""

    def __init__(self, name, replies, supports_images=False):
        self.name = name
        self.replies = list(replies)
        self.supports_images = supports_images
        self.calls = []

    def chat(self, messages, json_mode=False):
        self.calls.append(messages)
        if not self.replies:
            raise AssertionError(f"{self.name}: no scripted reply left")
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r)


class LimitedLLM(ScriptedLLM):
    def chat(self, messages, json_mode=False):
        self.calls.append(messages)
        raise RateLimited(f"{self.name} limit", retry_after=30)


class FakeDesktop:
    """Records actions; 'screen' is a list of (text, box) the FakeOcr reports."""

    def __init__(self, screen=None):
        self.busy = threading.Event()
        self.actions = []
        self.screen = list(screen or [])
        self.mouse = (0, 0)
        self.on_action = None  # callback(desktop, action) to change the screen

    def screenshot(self):
        return Image.new("RGB", (1280, 800), "white")

    def mouse_position(self):
        return self.mouse

    def _record(self, *a):
        self.actions.append(a)
        if self.on_action:
            self.on_action(self, a)

    def click(self, x, y, button="left", clicks=1):
        self.mouse = (x, y)
        self._record("click", x, y, button, clicks)

    def type_text(self, text):
        self._record("type", text)

    def hotkey(self, *keys):
        self._record("key", *keys)

    def scroll(self, amount):
        self._record("scroll", amount)

    def open_url(self, url):
        self._record("open_url", url)

    def open_app(self, name):
        self._record("open_app", name)


class FakeOcr:
    def __init__(self, desktop: FakeDesktop):
        self.desktop = desktop

    def read(self, image):
        return [(box, text, 0.95) for text, box in self.desktop.screen]
