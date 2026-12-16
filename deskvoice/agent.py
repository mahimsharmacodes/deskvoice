"""The agent loop: plan, then look -> decide -> (confirm) -> act, until done."""

from __future__ import annotations

import platform
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .actions import FINAL_TYPES, Action, ActionError, execute, parse_action
from .llm import AllProvidersFailed, Message
from .memory import Memory
from .prompts import EXECUTOR_SYSTEM, PLANNER_SYSTEM, VERIFY_HINT, language_name
from .safety import TakeoverGuard, is_risky
from .screen import OcrEngine, observe

OS_NAME = {"Darwin": "macOS"}.get(platform.system(), platform.system()) or "desktop"


@dataclass
class Settings:
    max_steps: int = 40
    context_budget_tokens: int = 6000
    confirm_risky: bool = True
    use_vision: bool = False
    step_delay: float = 0.6
    dry_run: bool = False


@dataclass
class Result:
    ok: bool
    message: str
    steps: int
    log: list[str] = field(default_factory=list)


def _default_confirm(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes", "ha", "haan", "si", "oui")


class Agent:
    def __init__(self, planner, executor, summarizer, desktop, ocr: OcrEngine,
                 settings: Settings | None = None,
                 confirm: Callable[[str], bool] = _default_confirm,
                 ask: Callable[[str], str] = input,
                 say: Callable[[str], None] = print,
                 log: Callable[[str], None] = print,
                 stop_event: threading.Event | None = None,
                 os_name: str = OS_NAME):
        self.planner = planner
        self.executor = executor
        self.summarizer = summarizer
        self.desktop = desktop
        self.ocr = ocr
        self.settings = settings or Settings()
        self.confirm = confirm
        self.ask = ask
        self.say = say
        self.log = log
        self.stop_event = stop_event or threading.Event()
        self.os_name = os_name

    # ------------------------------------------------------------------ public
    def run(self, task: str, language: str | None = None,
            task_english: str | None = None) -> Result:
        self.stop_event.clear()
        s = self.settings
        lang = language_name(language)
        task_text = task if not task_english or task_english.strip() == task.strip() \
            else f"{task}\n(English: {task_english})"
        memory = Memory(self.summarizer, s.context_budget_tokens, log=self.log)
        guard = TakeoverGuard(self.desktop)
        history: list[str] = []

        try:
            plan = self._plan(task_text)
        except AllProvidersFailed as e:
            return self._finish(False, f"No AI model is available: {e}", 0, history)
        self.log("Plan:\n" + plan)
        replanned = False
        repeats, last_desc = 0, None

        for step in range(1, s.max_steps + 1):
            if self.stop_event.is_set():
                return self._finish(False, "Stopped.", step - 1, history)
            if guard.user_moved():
                if not self.confirm("You moved the mouse, so I paused. Continue?"):
                    return self._finish(False, "Stopped: you took over.", step - 1, history)
            obs = observe(self.desktop.screenshot(), self.ocr)

            try:
                action = self._decide(task_text, plan, memory, obs, lang)
            except AllProvidersFailed as e:
                return self._finish(False, f"No AI model is available: {e}", step, history)
            except ActionError as e:
                memory.add(f"Step {step}: invalid reply ({e})")
                continue
            desc = action.describe()
            self.log(f"[{step}] {action.thought} -> {desc}")
            history.append(desc)

            if action.type in FINAL_TYPES:
                if action.type == "done":
                    return self._finish(True, action.message or "Done.", step, history)
                if action.type == "ask_user":
                    answer = self.ask(action.message or "?")
                    memory.add(f"Step {step}: asked the user {action.message!r}; "
                               f"they answered {answer!r}")
                    continue
                # fail
                if not replanned:
                    replanned = True
                    memory.add(f"Step {step}: got stuck: {action.message}")
                    try:
                        plan = self._plan(task_text, memory.text())
                    except AllProvidersFailed as e:
                        return self._finish(False, f"No AI model is available: {e}", step, history)
                    self.log("New plan:\n" + plan)
                    continue
                return self._finish(False, action.message or "I couldn't do it.", step, history)

            repeats = repeats + 1 if desc == last_desc else 0
            last_desc = desc

            reason = is_risky(action, obs) if s.confirm_risky else None
            if reason and not self.confirm(f"About to {desc} ({reason}). Go ahead?"):
                memory.add(f"Step {step}: the user did NOT allow: {desc}. "
                           "Do not do it; finish or ask what they want instead.")
                continue

            if s.dry_run:
                result = "(dry run: not executed)"
            else:
                try:
                    result = execute(action, obs, self.desktop)
                except Exception as e:  # report to the model and keep going
                    result = f"FAILED: {e}"
            guard.remember()
            memory.add(f"Step {step}: {desc} -> {result}")
            if repeats >= 2:
                memory.add(VERIFY_HINT)
            memory.maybe_compact(task_text)
            time.sleep(s.step_delay)

        return self._finish(False, f"Stopped after {s.max_steps} steps without finishing.",
                            s.max_steps, history)

    # ----------------------------------------------------------------- helpers
    def _plan(self, task: str, progress: str | None = None) -> str:
        body = f"Task: {task}"
        if progress:
            body += f"\n\nThe first attempt got stuck. What happened:\n{progress}\n\nMake a new plan."
        return self.planner.chat([
            Message("system", PLANNER_SYSTEM.format(os=self.os_name)),
            Message("user", body),
        ]).strip()

    def _decide(self, task, plan, memory: Memory, obs, lang) -> Action:
        images = [obs.png_b64()] if self.settings.use_vision and \
            getattr(self.executor, "supports_images", False) else []
        messages = [
            Message("system", EXECUTOR_SYSTEM.format(os=self.os_name, language=lang)),
            Message("user", f"Task: {task}\n\nPlan:\n{plan}\n\n{memory.text()}\n\n"
                            f"{obs.describe()}\n\nWhat is the next action? Reply with JSON only.",
                    images=images),
        ]
        reply = self.executor.chat(messages, json_mode=True)
        try:
            return parse_action(reply)
        except ActionError as e:
            messages += [Message("assistant", reply),
                         Message("user", f"That was not valid: {e}. Reply with ONE JSON object.")]
            return parse_action(self.executor.chat(messages, json_mode=True))

    def _finish(self, ok: bool, message: str, steps: int, history: list[str]) -> Result:
        self.say(message)
        return Result(ok, message, steps, history)
