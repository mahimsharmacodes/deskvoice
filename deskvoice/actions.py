"""The actions the model can take, parsed from its JSON reply and carried out."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

from .desktop import Desktop
from .screen import Element, Observation

ACTION_TYPES = {
    "click", "double_click", "right_click", "type", "key", "scroll",
    "open_app", "open_url", "wait", "done", "fail", "ask_user",
}
FINAL_TYPES = {"done", "fail", "ask_user"}


class ActionError(ValueError):
    """The model's reply could not be turned into a valid action."""


@dataclass
class Action:
    type: str
    target: str | int | None = None
    text: str | None = None
    keys: str | None = None
    enter: bool = False
    url: str | None = None
    app: str | None = None
    direction: str = "down"
    amount: int = 5
    seconds: float = 1.0
    message: str | None = None
    risky: bool = False
    thought: str = ""
    raw: dict = field(default_factory=dict, repr=False)

    def describe(self) -> str:
        t = self.type
        if t in ("click", "double_click", "right_click"):
            return f"{t} {self.target!r}"
        if t == "type":
            where = f" into {self.target!r}" if self.target is not None else ""
            return f"type {self.text!r}{where}" + (" + Enter" if self.enter else "")
        if t == "key":
            return f"press {self.keys}"
        if t == "scroll":
            return f"scroll {self.direction} {self.amount}"
        if t == "open_app":
            return f"open app {self.app!r}"
        if t == "open_url":
            return f"open {self.url}"
        if t == "wait":
            return f"wait {self.seconds}s"
        return f"{t}: {self.message}"


def extract_json(reply: str) -> dict:
    """Models often wrap JSON in prose or ``` fences; pull out the first object."""
    reply = reply.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", reply, re.S)
    candidates = [fence.group(1)] if fence else []
    start = reply.find("{")
    if start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(reply)):
            c = reply[i]
            if in_str:
                if esc:
                    esc = False
                elif c == "\\":
                    esc = True
                elif c == '"':
                    in_str = False
            elif c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    candidates.append(reply[start:i + 1])
                    break
    for c in candidates:
        try:
            value = json.loads(c)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ActionError("reply did not contain a JSON object")


def parse_action(reply: str) -> Action:
    data = extract_json(reply)
    inner = data.get("action")
    if isinstance(inner, dict):  # tolerate {"action": {"type": ...}}
        data = {**data, **inner}
        inner = inner.get("type")
    kind = str(inner or data.get("type") or "").strip().lower().replace(" ", "_")
    if kind not in ACTION_TYPES:
        raise ActionError(f"unknown action {kind!r}; use one of {sorted(ACTION_TYPES)}")

    target = data.get("target", data.get("element"))
    if isinstance(target, str) and target.strip().isdigit():
        target = int(target.strip())
    a = Action(
        type=kind,
        target=target,
        text=data.get("text"),
        keys=data.get("keys") or data.get("key"),
        enter=bool(data.get("enter", False)),
        url=data.get("url"),
        app=data.get("app") or data.get("name"),
        direction=str(data.get("direction", "down")).lower(),
        amount=_int(data.get("amount"), 5),
        seconds=min(max(_float(data.get("seconds"), 1.0), 0.0), 30.0),
        message=data.get("message") or data.get("summary") or data.get("question")
        or data.get("reason"),
        risky=bool(data.get("risky", False)),
        thought=str(data.get("thought", "")),
        raw=data,
    )
    _validate(a)
    return a


def _validate(a: Action) -> None:
    need = {
        "click": a.target, "double_click": a.target, "right_click": a.target,
        "type": a.text, "key": a.keys, "open_app": a.app, "open_url": a.url,
    }
    if a.type in need and need[a.type] in (None, ""):
        field_name = {"type": "text", "key": "keys", "open_app": "app",
                      "open_url": "url"}.get(a.type, "target")
        raise ActionError(f"action {a.type!r} needs '{field_name}'")
    if a.type == "scroll" and a.direction not in ("up", "down"):
        raise ActionError("scroll direction must be 'up' or 'down'")


def _int(v, default):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _float(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def resolve(target, obs: Observation) -> Element | None:
    if isinstance(target, int):
        return obs.get(target)
    if isinstance(target, str):
        return obs.find_text(target)
    return None


def execute(a: Action, obs: Observation, desktop: Desktop) -> str:
    """Carry out a non-final action. Returns what happened, for the model to read."""
    if a.type in ("click", "double_click", "right_click"):
        el = resolve(a.target, obs)
        if el is None:
            return f"FAILED: no element {a.target!r} on screen. Pick an id from the list."
        x, y = el.center
        desktop.click(x, y, button="right" if a.type == "right_click" else "left",
                      clicks=2 if a.type == "double_click" else 1)
        return f'clicked [{el.id}] "{el.text}"'

    if a.type == "type":
        note = ""
        if a.target is not None:
            el = resolve(a.target, obs)
            if el is None:
                return f"FAILED: no element {a.target!r} to type into."
            desktop.click(*el.center)
            time.sleep(0.2)
            note = f' into [{el.id}] "{el.text}"'
        desktop.type_text(a.text or "")
        if a.enter:
            desktop.hotkey("enter")
        return f"typed {a.text!r}{note}" + (" and pressed Enter" if a.enter else "")

    if a.type == "key":
        keys = [k for k in re.split(r"\s*\+\s*", a.keys or "") if k]
        desktop.hotkey(*keys)
        return f"pressed {'+'.join(keys)}"

    if a.type == "scroll":
        desktop.scroll(a.amount if a.direction == "up" else -a.amount)
        return f"scrolled {a.direction}"

    if a.type == "open_app":
        desktop.open_app(a.app or "")
        time.sleep(1.5)
        return f"asked the system to open {a.app!r}"

    if a.type == "open_url":
        desktop.open_url(a.url or "")
        time.sleep(2.0)
        return f"opened {a.url}"

    if a.type == "wait":
        time.sleep(a.seconds)
        return f"waited {a.seconds}s"

    raise ActionError(f"{a.type!r} is not an action that can be executed")
