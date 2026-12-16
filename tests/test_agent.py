"""The full agent loop with a scripted model, a fake desktop and fake OCR."""

from deskvoice.agent import Agent, Settings
from deskvoice.llm import ProviderError, Router
from fakes import FakeDesktop, FakeOcr, ScriptedLLM

FAST = dict(step_delay=0)


def make(executor_replies, screen=None, planner_replies=("1. do it",), settings=None,
         confirm=lambda q: True, ask=lambda q: "Rahul"):
    d = FakeDesktop(screen)
    said, asked, confirms = [], [], []
    planner = ScriptedLLM("planner", list(planner_replies))
    executor = ScriptedLLM("executor", executor_replies)

    def _confirm(q):
        confirms.append(q)
        return confirm(q)

    def _ask(q):
        asked.append(q)
        return ask(q)

    agent = Agent(planner, executor, None, d, FakeOcr(d), settings or Settings(**FAST),
                  confirm=_confirm, ask=_ask, say=said.append, log=lambda *_: None)
    return agent, d, executor, said, asked, confirms


def test_completes_a_task_and_reports_in_users_language():
    screen = [("Search", (100, 10, 200, 30))]
    agent, d, executor, said, *_ = make([
        {"thought": "open notepad", "action": "open_app", "app": "notepad"},
        {"action": "type", "target": 1, "text": "नमस्ते", "enter": True},
        {"action": "done", "message": "हो गया"},
    ], screen)
    res = agent.run("notepad kholo aur namaste likho", language="hi",
                    task_english="open notepad and write namaste")
    assert res.ok and res.steps == 3
    assert said == ["हो गया"]
    assert d.actions[0] == ("open_app", "notepad")
    assert ("type", "नमस्ते") in d.actions
    system, user = executor.calls[0]
    assert "Hindi" in system.content
    assert "(English: open notepad and write namaste)" in user.content
    assert '[1] "Search"' in user.content


def test_risky_click_needs_confirmation_and_refusal_is_respected():
    screen = [("Send", (0, 0, 40, 20))]
    agent, d, executor, said, _, confirms = make([
        {"action": "click", "target": 1},
        {"action": "done", "message": "not sent"},
    ], screen, confirm=lambda q: False)
    res = agent.run("send it")
    assert res.ok
    assert d.actions == []  # nothing was clicked
    assert "Send" in confirms[0]
    assert "did NOT allow" in executor.calls[1][1].content


def test_dry_run_touches_nothing():
    agent, d, *_ = make([{"action": "open_url", "url": "example.com"},
                         {"action": "done", "message": "ok"}],
                        settings=Settings(dry_run=True, **FAST))
    assert agent.run("x").ok
    assert d.actions == []


def test_invalid_reply_gets_one_correction_round():
    agent, d, executor, *_ = make([
        "I think we should click the button",  # not JSON
        {"action": "key", "keys": "enter"},
        {"action": "done", "message": "ok"},
    ])
    assert agent.run("x").ok
    assert d.actions == [("key", "enter")]
    assert "not valid" in executor.calls[1][-1].content


def test_ask_user_answer_goes_into_memory():
    agent, d, executor, said, asked, _ = make([
        {"action": "ask_user", "message": "Who should I message?"},
        {"action": "done", "message": "ok"},
    ])
    agent.run("message my friend")
    assert asked == ["Who should I message?"]
    assert "'Rahul'" in executor.calls[1][1].content


def test_fail_replans_once_then_gives_up():
    agent, d, executor, said, *_ = make(
        [{"action": "fail", "message": "can't find it"},
         {"action": "fail", "message": "still can't"}],
        planner_replies=["1. try A", "1. try B"])
    res = agent.run("x")
    assert not res.ok and said == ["still can't"]
    assert len(agent.planner.calls) == 2


def test_user_taking_over_the_mouse_pauses_and_can_stop():
    agent, d, *_ = make([{"action": "click", "target": 1}, {"action": "done"}],
                        [("OK", (0, 0, 10, 10))], confirm=lambda q: False)

    positions = iter([(5, 5), (900, 700)])  # after the agent's click, then the user's move
    d.mouse_position = lambda: next(positions)
    res = agent.run("x")
    assert not res.ok and "took over" in res.message


def test_stop_event_and_step_limit():
    agent, d, *_ = make([{"action": "wait", "seconds": 0}] * 3,
                        settings=Settings(max_steps=3, **FAST))
    res = agent.run("x")
    assert not res.ok and "3 steps" in res.message


def test_repeating_the_same_action_triggers_a_hint():
    agent, d, executor, *_ = make([{"action": "key", "keys": "tab"}] * 3
                                  + [{"action": "done", "message": "ok"}])
    agent.run("x")
    assert "different approach" in executor.calls[3][1].content


def test_falls_back_to_next_provider_when_first_is_down():
    d = FakeDesktop()
    down = ScriptedLLM("gemini", [ProviderError("offline")] * 5)
    local = ScriptedLLM("local", [{"action": "done", "message": "ok"}])
    planner = Router("planner", [ScriptedLLM("p", ["1. x"])], log=lambda *_: None)
    executor = Router("executor", [down, local], log=lambda *_: None)
    agent = Agent(planner, executor, None, d, FakeOcr(d), Settings(**FAST),
                  say=lambda *_: None, log=lambda *_: None)
    assert agent.run("x").ok
