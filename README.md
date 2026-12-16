# DeskVoice

**Talk to your PC in any language, and it does the work.**

Press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Space</kbd> in any app and say what you want:

> "WhatsApp Web kholo aur Rahul ka chat dhundo"
> "Open Notepad and write a shopping list: milk, eggs, bread"
> "Busca el clima de mañana en Madrid"

DeskVoice listens, works out a plan, and then operates your mouse and keyboard step by step,
the way you would. When it's done it tells you, out loud and in your language.

- **Free and local.** Speech recognition, screen reading and the AI model all run on your own
  machine (through [Ollama](https://ollama.com)). Free API tiers (Gemini, Groq, OpenRouter) are
  optional extras.
- **Any language.** Whisper recognizes about 100 languages and detects which one you're speaking.
- **You stay in charge.** It asks before anything risky (sending, deleting, paying, submitting).
  Press <kbd>Esc</kbd> to stop it, or just move the mouse to take over.
- **Windows, macOS and Linux (X11).**
- **Open source** (MIT).

> Status: early (v0.1). The pipeline is tested end to end on a real screen with a scripted model,
> but not yet with real voice hardware and local models together. Please try it and open issues.

## How it works

```
hotkey ─► record until you pause ─► Whisper (text + language + English translation)
       ─► planner model: short plan
       ─► loop: screenshot ─► OCR: numbered list of what's on screen
                ─► executor model picks ONE action (click 12, type "...", open_app, ...)
                ─► risky? ask you ─► mouse/keyboard ─► remember what happened
                ─► memory full? summarizer writes a handoff note and the loop continues fresh
       ─► "Done: ..." spoken in your language
```

- **Seeing the screen:** OCR turns every piece of visible text into a numbered element, so even a
  small text-only model can say "click element 12" instead of guessing pixel positions. With
  `use_vision = true`, a vision model also sees the screenshot (icons, images, any script).
- **Several models working together:** separate *planner*, *executor* and *summarizer* roles. Each
  role has a list of providers. If one hits its rate limit or is down, the next takes over
  automatically, and the first is retried after a cool-down.
- **Long tasks:** when the step history gets near the context budget, the summarizer writes a
  handoff note (goal, done so far, current screen, what's left, key facts) and the older steps are
  dropped. Small local models keep working on long tasks this way.
- **Opening apps** works like a person does it: <kbd>Win</kbd> (or <kbd>Cmd</kbd>+<kbd>Space</kbd>),
  type the name, <kbd>Enter</kbd>. Text in non-Latin scripts is pasted through the clipboard,
  because keyboards can't "type" it key by key.

## Install

You need **Python 3.11+** and **[Ollama](https://ollama.com/download)**.

1. Get a local model (about 5 GB):

   ```bash
   ollama pull qwen2.5:7b
   ```

   Optional, for seeing icons and non-Latin text on screen (about 6 GB):

   ```bash
   ollama pull qwen2.5vl:7b
   ```

2. Install DeskVoice with voice support:

   ```bash
   pip install "deskvoice[voice] @ git+https://github.com/mahimsharmacodes/deskvoice"
   ```

   **Linux** also needs:

   ```bash
   sudo apt install python3-tk xclip libportaudio2 espeak-ng
   ```

   **macOS:** the first time, allow your terminal under System Settings > Privacy & Security >
   **Accessibility**, **Screen Recording** and **Microphone**.

3. Check everything:

   ```bash
   deskvoice doctor
   ```

## Use

Voice mode (the main way to use it):

```bash
deskvoice
```

Then press <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>Space</kbd> anywhere and speak. It stops listening
when you pause.

Type instead of speaking:

```bash
deskvoice chat
```

One task, then exit:

```bash
deskvoice run "open notepad and type hello world"
```

See what it would do without touching anything:

```bash
deskvoice run --dry-run "open youtube and search lofi music"
```

### Safety controls

| You do | It does |
|---|---|
| Press <kbd>Esc</kbd> | Stops the current task |
| Move the mouse | Pauses and asks whether to continue |
| Slam the mouse into a screen corner | Emergency stop (pyautogui failsafe) |
| Nothing | Before risky actions (send, delete, pay, submit...) it asks you; say "yes" / "haan" / "sí"... or anything else for no |

It also stops after `max_steps` actions (default 40) and never types passwords or payment details
unless you put them in the command.

## Configure

Copy [`config.example.toml`](config.example.toml) to `~/.deskvoice/config.toml` and edit it. For
example, use Gemini's free tier for planning, Groq as a fallback, and your local model when both
are limited:

```toml
[providers.gemini]
type = "gemini"
model = "<a current Gemini Flash model>"
api_key_env = "GEMINI_API_KEY"

[providers.local]
type = "ollama"
model = "qwen2.5:7b"

[roles]
planner = ["gemini", "local"]
executor = ["local"]
summarizer = ["local"]
```

API keys stay in environment variables, never in the file. Providers without a key are skipped.

Whisper model sizes: `base` (fastest), `small` (default), `medium` (noticeably better for Hindi and
other Indian languages), `large-v3` (best, needs a strong PC or GPU).

## Limitations

- **Small local models are much weaker than big cloud models.** Simple tasks (open an app, search,
  fill a field) work best. For complex tasks use a bigger local model or a free API planner.
- **OCR reads text, not icons.** Buttons that are only icons need `use_vision = true` with a vision
  model, or the agent uses keyboard shortcuts.
- **The built-in OCR reads Latin script and Chinese.** For screens in Hindi, Arabic and other
  scripts, use a vision model. Your *voice* commands can be in any language either way.
- **Linux:** X11 works. Wayland blocks synthetic input and screenshots for most apps.
- **Speed:** each step takes a screenshot, OCR and a model call, so expect a few seconds per action
  on a typical laptop.

## Troubleshooting

- `cannot reach Ollama`: start Ollama (open the app, or run `ollama serve`).
- `model ... is not pulled`: run the `ollama pull` command that `deskvoice doctor` prints.
- `You must install tkinter` (Linux): `sudo apt install python3-tk`.
- `PortAudio library not found` (Linux): `sudo apt install libportaudio2`.
- pip fails building `pyrect`/`pymsgbox` with `install_layout`: use a virtual environment and run
  `pip install -U pip setuptools wheel` first.
- It clicks the wrong thing: try `use_vision = true`, or a bigger model.

## Development

```bash
git clone https://github.com/mahimsharmacodes/deskvoice
```

```bash
cd deskvoice && pip install -e ".[dev,voice]"
```

```bash
pytest
```

The real-screen tests take over the mouse, so they only run when asked:

```bash
DESKVOICE_E2E=1 pytest -m e2e -s
```

Code map:

| File | What it does |
|---|---|
| `deskvoice/cli.py` | `deskvoice`, `chat`, `run`, `doctor` |
| `deskvoice/agent.py` | plan, then look → decide → confirm → act loop |
| `deskvoice/actions.py` | action JSON format, parsing, execution |
| `deskvoice/screen.py` | screenshot + OCR → numbered elements |
| `deskvoice/desktop.py` | mouse, keyboard, screenshots, opening apps |
| `deskvoice/safety.py` | risky-action check, takeover, Esc to stop |
| `deskvoice/memory.py` | step history and summarize-and-hand-off |
| `deskvoice/voice.py` | recording, Whisper, text-to-speech, hotkey |
| `deskvoice/llm/` | Ollama, OpenAI-compatible, Gemini, fallback router |
| `deskvoice/config.py` | config file → models per role |

See [HANDOFF.md](HANDOFF.md) for the project's background, decisions and roadmap.

## License

MIT
