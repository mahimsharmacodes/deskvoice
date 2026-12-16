"""Keeping the human in charge: confirm risky actions, let the user take over or stop."""

from __future__ import annotations

import math
import re
import threading

from .actions import Action, resolve
from .screen import Observation

# Words on a button or in a field that mean "this can't easily be undone".
RISKY_WORDS = [
    "send", "delete", "remove", "pay", "buy", "purchase", "order", "checkout",
    "submit", "confirm", "transfer", "publish", "post", "uninstall", "format",
    "erase", "empty trash", "empty recycle bin", "sign out", "log out",
    "shut down", "shutdown", "restart", "discard", "permanently",
]
RISKY_KEYS = {"delete", "shift+delete"}
_RISKY_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in RISKY_WORDS) + r")\b", re.I)


def is_risky(action: Action, obs: Observation) -> str | None:
    """Why this action needs the user's OK, or None if it doesn't."""
    if action.risky:
        return action.thought or "the agent marked this step as risky"
    if action.type in ("click", "double_click", "right_click"):
        el = resolve(action.target, obs)
        label = el.text if el else str(action.target)
        m = _RISKY_RE.search(label)
        if m:
            return f'clicking "{label}" ({m.group(1).lower()})'
    if action.type == "key" and action.keys:
        combo = "+".join(k.strip().lower() for k in action.keys.split("+"))
        if combo in RISKY_KEYS:
            return f"pressing {combo}"
    return None


class TakeoverGuard:
    """Notices when the user moves the mouse between the agent's actions."""

    def __init__(self, desktop, tolerance: int = 25):
        self.desktop = desktop
        self.tolerance = tolerance
        self._expected: tuple[int, int] | None = None

    def remember(self) -> None:
        self._expected = self.desktop.mouse_position()

    def user_moved(self) -> bool:
        if self._expected is None:
            return False
        x, y = self.desktop.mouse_position()
        ex, ey = self._expected
        return math.hypot(x - ex, y - ey) > self.tolerance


class EscListener:
    """Sets stop_event when the user presses Esc (ignores the agent's own key presses)."""

    def __init__(self, stop_event: threading.Event, desktop):
        self.stop_event = stop_event
        self.desktop = desktop
        self._listener = None

    def start(self) -> bool:
        try:
            from pynput import keyboard
        except Exception:
            return False

        def on_press(key):
            if key == keyboard.Key.esc and not self.desktop.busy.is_set():
                self.stop_event.set()

        self._listener = keyboard.Listener(on_press=on_press)
        self._listener.daemon = True
        self._listener.start()
        return True

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
