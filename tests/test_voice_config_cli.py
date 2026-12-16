import numpy as np
import pytest

from deskvoice.cli import is_yes, main
from deskvoice.config import load_config
from deskvoice.voice import SAMPLE_RATE, SilenceDetector, to_pynput_hotkey


def feed_all(det, audio, chunk=800):
    for i in range(0, len(audio), chunk):
        if det.feed(audio[i:i + chunk]):
            return i + chunk
    return None


def tone(seconds, amp):
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def noise(seconds, amp=0.002, seed=0):
    return (np.random.default_rng(seed).standard_normal(int(seconds * SAMPLE_RATE)) * amp
            ).astype(np.float32)


def test_silence_detector_stops_after_speech_then_pause():
    audio = np.concatenate([noise(0.5), tone(2.0, 0.3), noise(3.0)])
    end = feed_all(SilenceDetector(), audio)
    assert end is not None
    assert 3.6 <= end / SAMPLE_RATE <= 4.0  # 0.5 + 2.0 + ~1.2s of silence


def test_silence_detector_gives_up_when_nobody_speaks():
    det = SilenceDetector(no_speech_seconds=2)
    end = feed_all(det, noise(5))
    assert end is not None and not det.heard_speech


def test_silence_detector_max_length():
    det = SilenceDetector(max_seconds=3)
    assert feed_all(det, np.concatenate([noise(0.3), tone(10, 0.3)])) / SAMPLE_RATE <= 3.1


def test_hotkey_format():
    assert to_pynput_hotkey("ctrl+alt+space") == "<ctrl>+<alt>+<space>"
    assert to_pynput_hotkey("Win + D") == "<cmd>+d"


@pytest.mark.parametrize("text, yes", [
    ("yes", True), ("Haan", True), ("haan kar do", True), ("हाँ", True), ("ok.", True),
    ("sí", True), ("no", False), ("nahi", False), ("haan nahi", False), ("", False),
    ("maybe later", False),
])
def test_is_yes(text, yes):
    assert is_yes(text) is yes


def test_config_roles_fall_back_and_skip_providers_without_keys(tmp_path):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text("""
[agent]
max_steps = 12

[providers.gemini]
type = "gemini"
model = "some-gemini-model"
api_key_env = "GEMINI_API_KEY"

[providers.groq]
type = "openai"
base_url = "https://api.groq.com/openai/v1"
model = "some-groq-model"
api_key_env = "GROQ_API_KEY"

[providers.local]
type = "ollama"
model = "qwen2.5:7b"

[roles]
planner = ["gemini", "groq", "local"]
executor = ["local"]
""")
    cfg = load_config(cfg_file, env={"GROQ_API_KEY": "x"}, log=lambda *_: None)
    assert cfg.agent.max_steps == 12
    assert cfg.agent.confirm_risky is True  # default kept
    assert [p.name for p in cfg.roles["planner"].chain] == ["groq", "local"]
    assert [p.name for p in cfg.roles["summarizer"].chain] == ["local"]  # falls back to executor
    assert any("GEMINI_API_KEY" in s for s in cfg.skipped)


def test_config_unknown_provider_in_role_is_an_error(tmp_path):
    f = tmp_path / "c.toml"
    f.write_text('[providers.local]\nmodel="m"\n[roles]\nexecutor=["nope"]\n')
    with pytest.raises(ValueError, match="nope"):
        load_config(f, env={})


def test_cli_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "deskvoice" in capsys.readouterr().out


def test_example_config_loads():
    from pathlib import Path
    example = Path(__file__).resolve().parent.parent / "config.example.toml"
    cfg = load_config(example, env={}, log=lambda *_: None)
    assert [p.name for p in cfg.roles["executor"].chain] == ["local"]
    assert cfg.voice.hotkey == "ctrl+alt+space"
