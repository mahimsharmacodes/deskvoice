import pytest
from PIL import Image

from deskvoice.actions import parse_action
from deskvoice.llm import AllProvidersFailed, ProviderError, Router
from deskvoice.memory import Memory
from deskvoice.safety import TakeoverGuard, is_risky
from deskvoice.screen import observe
from fakes import FakeDesktop, FakeOcr, LimitedLLM, ScriptedLLM


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_router_falls_back_and_cools_down_limited_provider():
    clock = Clock()
    gemini = LimitedLLM("gemini", [])
    local = ScriptedLLM("local", ["a", "b", "c"])
    r = Router("planner", [gemini, local], clock=clock, log=lambda *_: None)
    assert r.chat([]) == "a" and r.last_used == "local"
    assert r.chat([]) == "b"
    assert len(gemini.calls) == 1  # skipped while cooling down (retry_after=30)
    clock.t = 31
    assert r.chat([]) == "c"
    assert len(gemini.calls) == 2  # tried again after the cool-down


def test_router_raises_when_everything_fails():
    bad = ScriptedLLM("x", [ProviderError("down")])
    with pytest.raises(AllProvidersFailed, match="down"):
        Router("executor", [bad], log=lambda *_: None).chat([])


def test_memory_writes_handoff_note_when_over_budget():
    summarizer = ScriptedLLM("sum", ["Goal: X. Done: opened app. Remaining: type text."])
    m = Memory(summarizer, budget_tokens=50, keep_last=2, log=lambda *_: None)
    for i in range(10):
        m.add(f"Step {i}: did something fairly long to fill the context window")
    assert m.maybe_compact("task X")
    assert m.handoffs == 1
    assert len(m.steps) == 2
    assert "Handoff note" in m.text() and "Remaining: type text" in m.text()
    assert "Step 0" in summarizer.calls[0][1].content  # old steps went to the summarizer


def test_memory_falls_back_to_digest_if_summarizer_fails():
    m = Memory(ScriptedLLM("sum", [ProviderError("down")]), budget_tokens=10, keep_last=1,
               log=lambda *_: None)
    for i in range(5):
        m.add(f"Step {i}: something")
    assert m.maybe_compact("t")
    assert "Step 0" in m.note


def test_memory_stays_put_under_budget():
    m = Memory(None, budget_tokens=10_000)
    m.add("Step 1")
    assert not m.maybe_compact("t")


def _obs(screen):
    d = FakeDesktop(screen)
    return observe(Image.new("RGB", (10, 10)), FakeOcr(d))


@pytest.mark.parametrize("reply, screen, risky", [
    ('{"action":"click","target":1}', [("Send", (0, 0, 9, 9))], True),
    ('{"action":"click","target":1}', [("Move to Recycle Bin? Delete", (0, 0, 9, 9))], True),
    ('{"action":"click","target":1}', [("Sender name", (0, 0, 9, 9))], False),
    ('{"action":"click","target":1}', [("Search", (0, 0, 9, 9))], False),
    ('{"action":"key","keys":"shift+delete"}', [], True),
    ('{"action":"type","text":"hi","risky":true}', [], True),
])
def test_is_risky(reply, screen, risky):
    assert bool(is_risky(parse_action(reply), _obs(screen))) is risky


def test_takeover_guard_notices_user_moving_mouse():
    d = FakeDesktop()
    g = TakeoverGuard(d)
    assert not g.user_moved()
    d.mouse = (100, 100)
    g.remember()
    d.mouse = (110, 105)
    assert not g.user_moved()
    d.mouse = (400, 300)
    assert g.user_moved()
