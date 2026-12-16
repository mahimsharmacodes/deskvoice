# DeskVoice: project handoff

Paste this file into a new chat (or point the new chat at it) to continue the work.
Last updated: 2026-12-16.

## 1. What we are building

**DeskVoice** is a free, open-source, local voice agent for your PC. You press a hotkey from
any app, say what you want in any language ("WhatsApp Web kholo aur Rahul ko hello bhejo",
"open Excel and make a table of my expenses"), and it does it by operating your real mouse
and keyboard, like a person would. It answers you in the same language, out loud.

It is inspired by OpenAI's **Skydive** (announced 2026-12-14: voice/text computer control in
the ChatGPT Mac app, Pro only, Mac only, closed source). DeskVoice differs:

- **Free and local:** uses Ollama models on your own machine; free API tiers (Gemini, Groq,
  OpenRouter) are optional extras.
- **Windows first**, plus macOS and Linux (X11). Skydive is Mac-only for now.
- **Open source** (MIT).
- Has its own name and branding. Do not call it Skydive or copy OpenAI's branding.

## 2. Decisions made in the conversation (and why)

1. **Original idea dropped:** automating the free chat websites of Claude.ai, ChatGPT and
   Gemini (by browser scripting *or* by simulating mouse/keyboard) and switching to a new chat
   when limits approach. Reasons: all three providers' terms forbid automated access to their
   consumer chat apps however the input is produced; accounts can be banned; free limits are
   per account, so a new chat doesn't reset them; and it's very fragile.
2. **Kept from the original idea:**
   - Several LLMs working together with roles: **planner** (the "head"), **executor** (does
     each step), **summarizer**.
   - **Summarize-and-hand-off:** when an agent's context gets near full, it writes a summary
     (goal, what's done, current state, what's left) and continues from that in a fresh
     context. Used here for context management, not to dodge limits.
   - **Automatic fallback:** when one provider hits a rate limit, the router moves to the next
     one (e.g. Gemini, then Groq, then local Ollama) and retries the limited one after a cooldown.
3. **Voice is the main interface**, in any language: local Whisper (faster-whisper) detects the
   language, transcribes, and also translates to English for small local models. Replies are
   written in the user's language and spoken with offline TTS (pyttsx3).
4. **How it sees the screen:** a screenshot plus OCR (RapidOCR, offline, pip-only). Each piece
   of visible text becomes a numbered element, so the model says "click 12" instead of guessing
   pixels. Optional: send the screenshot to a vision model (e.g. Ollama `qwen2.5vl`) too.
5. **Safety (Skydive-like):** asks for confirmation before risky actions (send, delete, pay,
   buy, submit, uninstall...). Esc or moving the mouse pauses the agent (user takeover).
   Slamming the mouse into a screen corner aborts (pyautogui failsafe). Hard step limit.
6. **Opening apps** works the way a person does: Win key / Cmd+Space, type the name, Enter.
   Non-English text is typed by pasting through the clipboard (keyboards can't type it directly).

## 3. Architecture

```
hotkey (Ctrl+Alt+Space) -> record voice until silence -> Whisper: text + language (+ English)
   -> planner LLM: short numbered plan
   -> loop (max_steps):
        stop/takeover check -> screenshot -> OCR -> numbered elements
        executor LLM (task, plan, memory, elements, [screenshot]) -> ONE JSON action
        risky? -> ask user (voice/terminal) -> execute with mouse/keyboard
        memory.add(step) -> if memory too big: summarizer writes a handoff note
   -> done/fail message in the user's language -> spoken + printed
```

Executor reply format (one action per turn, flat JSON):
```json
{"thought": "...", "action": "click|double_click|right_click|type|key|scroll|open_app|open_url|wait|done|fail|ask_user",
 "target": 12, "text": "...", "enter": true, "keys": "ctrl+l", "url": "...", "app": "...",
 "direction": "down", "amount": 5, "seconds": 2, "message": "...", "risky": false}
```
`target` may be an element id (int) or visible text ("Send").

## 4. Files: status

Project root: `deskvoice/` (Python 3.10+, package `deskvoice`).

| File | Status | What it does |
|---|---|---|
| `deskvoice/llm/base.py` | done | `Message`, `ProviderError`, `RateLimited`, `LLM` protocol |
| `deskvoice/llm/ollama.py` | done | Ollama `/api/chat`, JSON mode, images, `list_models()` |
| `deskvoice/llm/openai_compat.py` | done | Groq / OpenRouter / Mistral / LM Studio (`/chat/completions`) |
| `deskvoice/llm/gemini.py` | done | Gemini `generateContent` (key in `x-goog-api-key` header) |
| `deskvoice/llm/router.py` | done | Fallback chain with per-provider cooldown after 429 |
| `deskvoice/screen.py` | done | `Element`, `Observation` (`describe`, `get`, `find_text`, `png_b64`), `RapidOcr`, `observe()` |
| `deskvoice/desktop.py` | done | `RealDesktop`: mss screenshots, pyautogui input, HiDPI scale, clipboard paste for non-ASCII, `open_app` via system search, key aliases, `busy` flag |
| `deskvoice/actions.py` | done | `Action`, `extract_json` (tolerates prose/fences), `parse_action`, `resolve`, `execute` |
| `deskvoice/safety.py` | **todo** | see 5.1 |
| `deskvoice/memory.py` | **todo** | see 5.2 |
| `deskvoice/prompts.py` | **todo** | see 5.3 |
| `deskvoice/agent.py` | **todo** | see 5.4 |
| `deskvoice/voice.py` | **todo** | see 5.5 |
| `deskvoice/config.py` | **todo** | see 5.6 |
| `deskvoice/cli.py`, `__main__.py`, `__init__.py` | **todo** | see 5.7 |
| `pyproject.toml`, `config.example.toml`, `README.md`, `LICENSE` | **todo** | see 5.8 |
| `tests/` | **todo** | see 6 |

## 5. Next steps (in order)

### 5.1 `safety.py`
- `RISKY_WORDS`: send, delete, remove, pay, buy, purchase, order, checkout, submit, confirm,
  transfer, publish, post, uninstall, format, erase, empty trash, sign out, log out, shut down,
  restart. Also risky keys: `delete`, `shift+delete`.
- `is_risky(action, obs) -> str | None`: reason if the model set `risky: true`, the clicked
  element's text contains a risky word, or the keys are risky.
- `TakeoverGuard(desktop, tolerance=25)`: remember the mouse position after each agent action;
  before the next one, if the mouse moved more than the tolerance, the user took over -> pause.
- `stop_event: threading.Event`, set by an Esc listener (pynput). Ignore Esc while
  `desktop.busy` is set (that's the agent's own key press).

### 5.2 `memory.py`
- `Memory(summarizer, budget_tokens=6000, keep_last=4)`: `add(step)`, `text()`,
  `maybe_compact(task)`. Estimate tokens as chars/4. When over budget, ask the summarizer for
  a handoff note (goal, done, current screen state, remaining steps, important facts such as
  names/numbers typed), then keep only the note plus the last `keep_last` steps.

### 5.3 `prompts.py`
- `PLANNER_SYSTEM`: write 2-8 short numbered steps for the OS (pass `platform.system()`).
- `EXECUTOR_SYSTEM`: the JSON format above; rules: one action per reply; prefer keyboard
  shortcuts and `open_url`/`open_app`; target by element id; after typing in a search box use
  `enter: true`; set `risky: true` before sending messages, deleting, paying; use `done` with a
  short message in the user's language; use `ask_user` when information is missing.
- `SUMMARIZER_SYSTEM`: the handoff note format.

### 5.4 `agent.py`
- `Agent(planner, executor, summarizer, desktop, ocr, settings, confirm, ask, say, log, stop_event)`.
- `run(task, language=None, task_english=None) -> Result(ok, message, steps)`:
  1. plan = planner.chat(...)
  2. loop up to `max_steps`: check stop/takeover -> `observe(desktop.screenshot(), ocr)` ->
     build messages (system, task + English translation, plan, memory, `obs.describe()`;
     attach `obs.png_b64()` if the executor supports images and `use_vision` is on) ->
     `executor.chat(json_mode=True)` -> `parse_action`; on `ActionError` re-ask once with the
     error -> handle `done` / `fail` (re-plan once, then give up) / `ask_user` -> safety check
     -> `execute` (or log only in `--dry-run`) -> `memory.add` -> `memory.maybe_compact`.
  3. If the same action repeats 3 times, add a memory note telling the model to try something else.

### 5.5 `voice.py`
- `SilenceDetector(sample_rate=16000, silence_seconds=1.2, max_seconds=30)`: `feed(chunk) -> bool`
  (finished). Energy threshold adapts to the first 0.3s of background noise. Pure numpy, so it
  can be unit-tested with synthetic audio.
- `record_command()`: sounddevice `InputStream` + `SilenceDetector`, returns float32 audio.
- `Transcriber(model_size="small", device="auto", compute_type="int8")` using faster-whisper:
  `transcribe(audio) -> (text, language)`, `translate(audio) -> english`.
- `Speaker` with pyttsx3: try to choose a voice matching the language; fall back to default.
- `HotkeyListener`: pynput `GlobalHotKeys({"<ctrl>+<alt>+<space>": start})` plus an Esc
  listener for stop.
- Linux needs `sudo apt install libportaudio2 espeak-ng`.

### 5.6 `config.py`
- Load TOML (`tomllib`) from `--config`, else `~/.deskvoice/config.toml`, else built-in defaults
  (all roles on Ollama `qwen2.5:7b`).
- `[providers.<name>]` with `type = "ollama" | "openai" | "gemini"`, `model`, `base_url`,
  `api_key_env`, `vision`. Skip providers whose key env var is missing (log it).
- `[roles] planner/executor/summarizer = [provider names...]` -> `Router` per role.
- `[agent] max_steps, context_budget_tokens, confirm_risky, use_vision, step_delay`.
- `[voice] hotkey, whisper_model, translate_to_english, speak`.

### 5.7 `cli.py`
- `deskvoice` / `deskvoice listen`: hotkey voice mode (main mode).
- `deskvoice chat`: type commands in the terminal.
- `deskvoice run "task"`: one task, then exit.
- `deskvoice doctor`: check Ollama is reachable and models are pulled, screenshot + OCR work,
  microphone works, Whisper loads.
- Flags: `--config`, `--dry-run`, `--max-steps`, `--no-speak`, `-v`.

### 5.8 Packaging and docs
- `pyproject.toml`: deps `httpx pillow mss pyautogui pyperclip rapidocr_onnxruntime pynput numpy`;
  extra `voice = [faster-whisper, sounddevice, pyttsx3]`; script `deskvoice = deskvoice.cli:main`.
- Note: on some Debian/Ubuntu Pythons, pyautogui's dependencies fail to build with the system
  setuptools (`install_layout` error). Fix: use a venv and run `pip install -U pip setuptools wheel` first.
- README: install (Ollama, `ollama pull qwen2.5:7b`, optionally `qwen2.5vl:7b`), quick start,
  voice usage, safety controls, config examples, limitations, roadmap.

## 6. Testing plan
- Unit tests with fakes (no screen needed): `extract_json`/`parse_action`, `Router` fallback +
  cooldown (fake clock), `Memory` compaction, `is_risky`, `TakeoverGuard`, `SilenceDetector`
  with synthetic audio, and a full `Agent` run with a scripted fake LLM + fake desktop + fake OCR.
- End-to-end on Linux with Xvfb: open a local HTML page (text box + button) in a real Chromium
  window, run the real pipeline (mss + RapidOCR + pyautogui) with a scripted LLM, check that the
  page changed.
- Real-model test on your own PC: `ollama pull qwen2.5:7b`, then `deskvoice run "open notepad and type hello"`.

## 7. Known limitations (be honest in the README)
- Small local models are much weaker than Skydive's model: expect slower, less reliable runs
  on complex tasks. A bigger local model or a free API planner helps a lot.
- OCR only sees text, not icons; a vision model fixes that (`use_vision = true`).
- RapidOCR's default models read Latin script and Chinese; screens in Hindi, Arabic and other
  scripts need the vision model.
- Linux: X11 works; Wayland blocks synthetic input and screenshots for most apps.
- Not tested in the build container: real microphone, Whisper and TTS (no audio device and no
  model downloads there). Test these on a real PC first.
