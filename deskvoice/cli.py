"""Command line: `deskvoice` (voice, hotkey), `deskvoice chat`, `deskvoice run "..."`,
`deskvoice doctor`."""

from __future__ import annotations

import argparse
import sys
import threading

from . import __version__

YES_WORDS = {
    "yes", "yeah", "yep", "ok", "okay", "sure", "go", "go ahead", "do it", "confirm",
    "haan", "han", "ha", "ji", "haanji", "theek", "thik", "kar do", "karo",  # Hinglish
    "हाँ", "हां", "जी", "ठीक", "करो",  # Hindi
    "sí", "si", "oui", "ja", "da", "sim", "evet", "ndiyo", "naam", "نعم", "بله",
    "はい", "네", "是", "好", "对", "да",
}


def is_yes(text: str) -> bool:
    t = text.strip().lower().strip(".!?。！")
    if t in YES_WORDS:
        return True
    words = set(t.replace(",", " ").split())
    return bool(words & YES_WORDS) and not words & {"no", "nahi", "nahin", "mat", "नहीं",
                                                   "non", "nein", "não", "नही", "don't"}


def build_agent(cfg, args, say, confirm, ask, stop_event, log=print):
    from .agent import Agent
    from .desktop import RealDesktop
    from .screen import RapidOcr

    log("Loading screen reader (OCR)...")
    desktop = RealDesktop()
    ocr = RapidOcr()
    cfg.agent.dry_run = args.dry_run
    if args.max_steps:
        cfg.agent.max_steps = args.max_steps
    agent = Agent(cfg.roles["planner"], cfg.roles["executor"], cfg.roles["summarizer"],
                  desktop, ocr, cfg.agent, confirm=confirm, ask=ask, say=say, log=log,
                  stop_event=stop_event)
    return agent, desktop


def _load(args):
    from .config import load_config
    cfg = load_config(args.config)
    print(f"Config: {cfg.source}")
    for reason in cfg.skipped:
        print(f"  skipped provider {reason}")
    for role, router in cfg.roles.items():
        print(f"  {role}: {' > '.join(p.name for p in router.chain)}")
    return cfg


def cmd_text(args, task: str | None):
    """`run` (one task) and `chat` (keep asking)."""
    from .safety import EscListener

    cfg = _load(args)
    speaker = None
    if cfg.voice.speak and not args.no_speak:
        try:
            from .voice import Speaker
            speaker = Speaker()
        except Exception:
            speaker = None
    say = speaker.say if speaker else (lambda t, *a: print(f"DeskVoice: {t}"))
    stop = threading.Event()
    def confirm(question: str) -> bool:
        answer = input(f"{question} [y/N] ")
        return answer.strip().lower() in ("y", "yes") or is_yes(answer)

    agent, desktop = build_agent(cfg, args, say=say, confirm=confirm,
                                 ask=lambda q: input(f"{q}\n> "), stop_event=stop)
    esc = EscListener(stop, desktop)
    if esc.start():
        print("Press Esc or move the mouse to stop or take over.")
    try:
        if task:
            return 0 if agent.run(task).ok else 1
        while True:
            try:
                task = input("\nWhat should I do? (empty line to quit)\n> ").strip()
            except EOFError:
                break
            if not task:
                break
            agent.run(task)
    finally:
        esc.stop()
    return 0


def cmd_listen(args):
    """Main mode: press the hotkey anywhere, speak, and it does the task."""
    from .safety import EscListener
    from .voice import HotkeyListener, Speaker, Transcriber, record_command

    cfg = _load(args)
    print(f"Loading speech recognition (Whisper '{cfg.voice.whisper_model}')... "
          "the first run downloads the model.")
    transcriber = Transcriber(cfg.voice.whisper_model)
    speaker = Speaker(enabled=cfg.voice.speak and not args.no_speak)
    state = {"language": None}

    def say(text):
        speaker.say(text, state["language"])

    def listen() -> str:
        print("Listening...")
        audio = record_command()
        if not len(audio):
            return ""
        text, _ = transcriber.transcribe(audio)
        print(f"You: {text}")
        return text

    def confirm(question: str) -> bool:
        say(question)
        answer = listen()
        if not answer:
            answer = input(f"{question} [y/N] ")
        return is_yes(answer) or answer.strip().lower() in ("y", "yes")

    def ask(question: str) -> str:
        say(question)
        return listen() or input(f"{question}\n> ")

    stop = threading.Event()
    agent, desktop = build_agent(cfg, args, say=say, confirm=confirm, ask=ask, stop_event=stop)
    trigger = threading.Event()
    hotkey = HotkeyListener(cfg.voice.hotkey, trigger.set)
    hotkey.start()
    esc = EscListener(stop, desktop)
    esc.start()
    print(f"\nReady. Press {cfg.voice.hotkey.upper()} in any app and say what you want.")
    print("While it works: Esc stops it, moving the mouse pauses it, Ctrl+C here quits.")

    try:
        while True:
            trigger.wait()
            trigger.clear()
            audio = record_command()
            if not len(audio):
                print("(didn't hear anything)")
                continue
            text, language = transcriber.transcribe(audio)
            if not text:
                continue
            state["language"] = language
            english = None
            if language != "en" and cfg.voice.translate_to_english:
                english = transcriber.translate(audio)
            print(f"You ({language}): {text}" + (f"\n   (English: {english})" if english else ""))
            agent.run(text, language=language, task_english=english)
            trigger.clear()  # ignore presses that happened while working
    except KeyboardInterrupt:
        print("\nBye.")
    finally:
        hotkey.stop()
        esc.stop()
    return 0


def cmd_doctor(args):
    ok = True

    def check(name, fn):
        nonlocal ok
        try:
            detail = fn()
            print(f"  OK    {name}" + (f": {detail}" if detail else ""))
        except Exception as e:
            ok = False
            print(f"  FAIL  {name}: {e}")

    print(f"DeskVoice {__version__} doctor")
    cfg_holder = {}

    def config():
        from .config import load_config
        cfg_holder["cfg"] = load_config(args.config)
        return cfg_holder["cfg"].source
    check("config", config)

    def providers():
        from .llm.ollama import OllamaLLM
        cfg = cfg_holder["cfg"]
        notes = []
        seen = set()
        for router in cfg.roles.values():
            for p in router.chain:
                if p.name in seen:
                    continue
                seen.add(p.name)
                if isinstance(p, OllamaLLM):
                    models = p.list_models()
                    if p.model not in models and f"{p.model}:latest" not in models:
                        raise RuntimeError(f"Ollama is running but model '{p.model}' is not "
                                           f"pulled. Run: ollama pull {p.model}")
                    notes.append(f"{p.name}=ollama:{p.model}")
                else:
                    notes.append(f"{p.name}={p.model} (not called, to save your quota)")
        return ", ".join(notes)
    if "cfg" in cfg_holder:
        check("models", providers)

    shot = {}

    def screen():
        from .desktop import RealDesktop
        d = RealDesktop()
        shot["img"] = d.screenshot()
        return f"{shot['img'].width}x{shot['img'].height}, scale {d.scale:.2f}"
    check("screenshot + mouse/keyboard access", screen)

    def ocr():
        from .screen import RapidOcr, observe
        obs = observe(shot["img"], RapidOcr())
        return f"{len(obs.elements)} text elements found"
    check("OCR", ocr)

    def mic():
        import sounddevice as sd
        dev = sd.query_devices(kind="input")
        return dev["name"]
    check("microphone", mic)

    def whisper():
        from .voice import Transcriber
        Transcriber(cfg_holder["cfg"].voice.whisper_model if "cfg" in cfg_holder else "small")
        return "loaded"
    check("speech recognition (Whisper)", whisper)

    def tts():
        import pyttsx3
        engine = pyttsx3.init()
        return f"{len(engine.getProperty('voices') or [])} voices installed"
    check("text-to-speech", tts)

    print("All good." if ok else "Fix the FAIL lines above (see README > Troubleshooting).")
    return 0 if ok else 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="deskvoice",
                                description="A local voice agent that uses your PC for you.")
    p.add_argument("--version", action="version", version=f"deskvoice {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", help="path to config.toml (default ~/.deskvoice/config.toml)")
    common.add_argument("--dry-run", action="store_true",
                        help="plan and decide but don't touch the mouse or keyboard")
    common.add_argument("--max-steps", type=int, help="stop after this many actions")
    common.add_argument("--no-speak", action="store_true", help="print replies, don't speak")
    sub = p.add_subparsers(dest="command")
    sub.add_parser("listen", parents=[common], help="voice mode with a global hotkey (default)")
    sub.add_parser("chat", parents=[common], help="type commands in this terminal")
    r = sub.add_parser("run", parents=[common], help="do one typed task, then exit")
    r.add_argument("task", nargs="+")
    sub.add_parser("doctor", parents=[common], help="check that everything is set up")

    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0].startswith("--") and argv[0] not in ("--help", "-h", "--version"):
        argv = ["listen", *argv]
    args = p.parse_args(argv)

    if args.command == "run":
        return cmd_text(args, " ".join(args.task))
    if args.command == "chat":
        return cmd_text(args, None)
    if args.command == "doctor":
        return cmd_doctor(args)
    return cmd_listen(args)


if __name__ == "__main__":
    sys.exit(main())
