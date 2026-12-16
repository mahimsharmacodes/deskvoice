"""Step history with summarize-and-hand-off.

When the history grows past the budget, a summarizer model writes a handoff
note (goal, done, current state, what's left, key facts) and the older steps
are replaced by it. The agent keeps going with a small, fresh context, which
matters a lot for local models with short context windows.
"""

from __future__ import annotations

from .llm import Message
from .prompts import SUMMARIZER_SYSTEM


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


class Memory:
    def __init__(self, summarizer=None, budget_tokens: int = 6000, keep_last: int = 4,
                 log=print):
        self.summarizer = summarizer
        self.budget_tokens = budget_tokens
        self.keep_last = keep_last
        self.log = log
        self.note: str = ""
        self.steps: list[str] = []
        self.handoffs = 0

    def add(self, step: str) -> None:
        self.steps.append(step)

    def text(self) -> str:
        parts = []
        if self.note:
            parts.append("Handoff note (summary of earlier steps):\n" + self.note)
        if self.steps:
            parts.append("Recent steps:\n" + "\n".join(self.steps))
        return "\n\n".join(parts) if parts else "(nothing done yet)"

    def maybe_compact(self, task: str) -> bool:
        if estimate_tokens(self.text()) <= self.budget_tokens:
            return False
        if len(self.steps) <= self.keep_last:
            return False
        old, recent = self.steps[:-self.keep_last], self.steps[-self.keep_last:]
        note = self._summarize(task, old)
        self.note, self.steps = note, recent
        self.handoffs += 1
        self.log(f"[memory] context near its limit; wrote handoff note #{self.handoffs}")
        return True

    def _summarize(self, task: str, old_steps: list[str]) -> str:
        body = (f"Task: {task}\n\n"
                + (f"Previous handoff note:\n{self.note}\n\n" if self.note else "")
                + "Steps to fold into the note:\n" + "\n".join(old_steps))
        if self.summarizer is not None:
            try:
                return self.summarizer.chat([Message("system", SUMMARIZER_SYSTEM),
                                             Message("user", body)]).strip()
            except Exception as e:  # never lose the run because the summary failed
                self.log(f"[memory] summarizer failed ({e}); keeping a plain digest")
        # Fallback: a compact digest without a model.
        digest = [s if len(s) <= 160 else s[:157] + "..." for s in old_steps[-12:]]
        return ((self.note + "\n") if self.note else "") + "\n".join(digest)
