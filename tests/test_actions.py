import pytest
from PIL import Image

from deskvoice.actions import ActionError, execute, extract_json, parse_action
from deskvoice.screen import observe
from fakes import FakeDesktop, FakeOcr


def test_extract_json_from_prose_and_fences():
    assert extract_json('Sure! {"action": "wait"} hope that helps') == {"action": "wait"}
    assert extract_json('```json\n{"a": "}"}\n```') == {"a": "}"}
    assert extract_json('{"text": "brace { inside"}') == {"text": "brace { inside"}
    with pytest.raises(ActionError):
        extract_json("no json here")


def test_parse_flat_and_nested_forms():
    a = parse_action('{"thought": "t", "action": "click", "target": "12"}')
    assert (a.type, a.target) == ("click", 12)
    b = parse_action('{"action": {"type": "type", "text": "hi", "enter": true}}')
    assert (b.type, b.text, b.enter) == ("type", "hi", True)
    c = parse_action('{"action": "done", "summary": "finished"}')
    assert c.message == "finished"


@pytest.mark.parametrize("reply, msg", [
    ('{"action": "fly"}', "unknown action"),
    ('{"action": "click"}', "needs 'target'"),
    ('{"action": "type"}', "needs 'text'"),
    ('{"action": "scroll", "direction": "left"}', "direction"),
])
def test_parse_rejects_bad_actions(reply, msg):
    with pytest.raises(ActionError, match=msg):
        parse_action(reply)


def test_wait_seconds_are_capped():
    assert parse_action('{"action": "wait", "seconds": 999}').seconds == 30


def _obs(desktop):
    return observe(Image.new("RGB", (100, 100)), FakeOcr(desktop))


def test_execute_click_by_id_and_by_text():
    d = FakeDesktop([("Search", (10, 10, 50, 30)), ("Send message", (10, 60, 90, 80))])
    obs = _obs(d)
    assert "clicked [1]" in execute(parse_action('{"action":"click","target":1}'), obs, d)
    assert d.actions[-1] == ("click", 30, 20, "left", 1)
    execute(parse_action('{"action":"double_click","target":"send"}'), obs, d)
    assert d.actions[-1] == ("click", 50, 70, "left", 2)


def test_execute_missing_target_reports_failure_instead_of_crashing():
    d = FakeDesktop([])
    result = execute(parse_action('{"action":"click","target":5}'), _obs(d), d)
    assert result.startswith("FAILED")
    assert d.actions == []


def test_execute_type_into_field_then_enter_and_keys():
    d = FakeDesktop([("Search", (0, 0, 20, 20))])
    execute(parse_action('{"action":"type","target":1,"text":"weather","enter":true}'), _obs(d), d)
    assert d.actions == [("click", 10, 10, "left", 1), ("type", "weather"), ("key", "enter")]
    execute(parse_action('{"action":"key","keys":"ctrl + shift + t"}'), _obs(d), d)
    assert d.actions[-1] == ("key", "ctrl", "shift", "t")
