"""Controlling the real mouse and keyboard (Windows, macOS, Linux/X11)."""

from __future__ import annotations

import platform
import shutil
import subprocess
import threading
import time
import webbrowser
from typing import Protocol

from PIL import Image

SYSTEM = platform.system()  # "Windows", "Darwin" or "Linux"
PASTE = ("command", "v") if SYSTEM == "Darwin" else ("ctrl", "v")


class Desktop(Protocol):
    busy: threading.Event  # set while the agent itself is pressing keys / moving the mouse

    def screenshot(self) -> Image.Image: ...
    def mouse_position(self) -> tuple[int, int]: ...
    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None: ...
    def type_text(self, text: str) -> None: ...
    def hotkey(self, *keys: str) -> None: ...
    def scroll(self, amount: int) -> None: ...
    def open_url(self, url: str) -> None: ...
    def open_app(self, name: str) -> None: ...


class RealDesktop:
    """All positions are in screenshot pixels; this class converts to the OS's
    own coordinates (they differ on HiDPI/Retina screens)."""

    def __init__(self):
        import mss
        import pyautogui

        pyautogui.FAILSAFE = True  # slam the mouse into a screen corner to abort
        pyautogui.PAUSE = 0.05
        self._gui = pyautogui
        self._mss = (getattr(mss, "MSS", None) or mss.mss)()
        self.busy = threading.Event()
        shot = self.screenshot()
        logical_w, _ = pyautogui.size()
        self.scale = shot.width / logical_w if logical_w else 1.0

    def screenshot(self) -> Image.Image:
        monitor = self._mss.monitors[1]  # primary monitor
        raw = self._mss.grab(monitor)
        return Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

    def mouse_position(self) -> tuple[int, int]:
        x, y = self._gui.position()
        return int(x * self.scale), int(y * self.scale)

    def _act(self, fn, *args, **kwargs):
        self.busy.set()
        try:
            return fn(*args, **kwargs)
        finally:
            time.sleep(0.05)
            self.busy.clear()

    def click(self, x, y, button="left", clicks=1):
        self._act(self._gui.click, x / self.scale, y / self.scale,
                  button=button, clicks=clicks, interval=0.08, duration=0.15)

    def type_text(self, text):
        if text.isascii():
            self._act(self._gui.write, text, interval=0.01)
            return
        # Hindi, Arabic, Chinese, emoji...: keyboards can't "type" these directly,
        # so paste them through the clipboard and put the old clipboard back.
        import pyperclip
        try:
            old = pyperclip.paste()
        except Exception:
            old = None
        pyperclip.copy(text)
        self._act(self._gui.hotkey, *PASTE)
        time.sleep(0.2)
        if old is not None:
            pyperclip.copy(old)

    def hotkey(self, *keys):
        keys = tuple(_normalize_key(k) for k in keys)
        if len(keys) == 1:
            self._act(self._gui.press, keys[0])
        else:
            self._act(self._gui.hotkey, *keys)

    def scroll(self, amount):
        self._act(self._gui.scroll, amount * 100 if SYSTEM != "Darwin" else amount)

    def open_url(self, url):
        if "://" not in url:
            url = "https://" + url
        webbrowser.open(url)

    def open_app(self, name):
        """Open an app the way a person would: through the system's search."""
        if SYSTEM == "Windows":
            self.hotkey("win")
        elif SYSTEM == "Darwin":
            self.hotkey("command", "space")
        else:
            exe = shutil.which(name) or shutil.which(name.lower().replace(" ", "-"))
            if exe:
                subprocess.Popen([exe], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
            if shutil.which("gtk-launch") and subprocess.run(
                    ["gtk-launch", name.lower()], capture_output=True).returncode == 0:
                return
            self.hotkey("win")  # GNOME / KDE activities search
        time.sleep(0.8)
        self.type_text(name)
        time.sleep(0.8)
        self.hotkey("enter")


_KEY_ALIASES = {
    "control": "ctrl", "cmd": "command", "super": "win", "windows": "win",
    "meta": "win", "return": "enter", "escape": "esc", "del": "delete",
    "pgdn": "pagedown", "pgup": "pageup", "arrowup": "up", "arrowdown": "down",
    "arrowleft": "left", "arrowright": "right", "option": "alt",
}


def _normalize_key(key: str) -> str:
    k = key.strip().lower()
    return _KEY_ALIASES.get(k, k)
