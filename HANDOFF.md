# DeskVoice: project handoff

Paste this file into a new chat (or point the new chat at it) to continue the work.
Last updated: 2026-12-16 (v0.1 complete and pushed).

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

## 4. Status: v0.1 is complete

All modules are written, tested and pushed to `main` of
https://github.com/mahimsharmacodes/deskvoice (Python 3.11+, package `deskvoice`).

| File | What it does |
|---|---|
| `deskvoice/llm/base.py` | `Message`, `ProviderError`, `RateLimited`, `LLM` protocol |
| `deskvoice/llm/ollama.py` | Ollama `/api/chat`, JSON mode, images, `list_models()` |
| `deskvoice/llm/openai_compat.py` | Groq / OpenRouter / Mistral / LM Studio (`/chat/completions`) |
| `deskvoice/llm/gemini.py` | Gemini `generateContent` (key in `x-goog-api-key` header) |
| `deskvoice/llm/router.py` | Fallback chain with per-provider cooldown after 429 |
| `deskvoice/screen.py` | `Observation` (numbered elements, `find_text`, `png_b64`), `RapidOcr`, `observe()` |
| `deskvoice/desktop.py` | `RealDesktop`: mss + pyautogui, HiDPI scale, clipboard paste for non-ASCII, `open_app` via system search |
| `deskvoice/actions.py` | Action JSON format, tolerant parsing, execution |
| `deskvoice/safety.py` | `is_risky`, `TakeoverGuard` (mouse moved), `EscListener` |
| `deskvoice/memory.py` | Step history + summarize-and-hand-off (digest fallback if the summarizer fails) |
| `deskvoice/prompts.py` | Planner / executor / summarizer prompts, language names |
| `deskvoice/agent.py` | Plan, then look -> decide -> confirm -> act; re-plan once on fail; repeat detection |
| `deskvoice/voice.py` | `SilenceDetector`, `record_command`, `Transcriber` (faster-whisper), `Speaker` (pyttsx3), `HotkeyListener` |
| `deskvoice/config.py` | TOML config -> `Router` per role; skips providers with no API key |
| `deskvoice/cli.py` | `deskvoice` (voice + hotkey), `chat`, `run`, `doctor`; multilingual yes/no |
| `README.md`, `config.example.toml`, `LICENSE` (MIT), `.github/workflows/tests.yml` | docs, config template, CI (unit tests on Linux/Windows/macOS + real-screen test on Xvfb) |

## 5. What has been verified (and what hasn't)

Verified in the build container:
- 57 unit tests pass on Python 3.12 and 3.13: action parsing, router fallback + cooldown,
  memory handoff, risky-action detection, takeover, silence detection with synthetic audio,
  config loading, multilingual yes/no, provider request formats (HTTP mocked), and full agent
  runs with a scripted model.
- 2 real-screen tests pass (Xvfb + real Chromium + real OCR + real mouse/keyboard, scripted model):
  filling a form and clicking a button; typing Hindi (नमस्ते) through the clipboard.

NOT verified yet (the container had no microphone, no speakers, no model downloads):
- A real Ollama model driving the agent. Prompts may need tuning once real models run.
- Microphone recording, Whisper transcription/translation, text-to-speech, the global hotkey.
- Windows and macOS on real machines (CI runs unit tests there, not the real-screen test).

## 6. Next steps (in order)

1. **Try it on your own PC** (Windows): install Ollama, `ollama pull qwen2.5:7b`,
   `pip install -e ".[voice]"`, run `deskvoice doctor`, then `deskvoice run --dry-run "open notepad"`,
   then without `--dry-run`, then voice mode. Note every failure.
2. **Tune the prompts** in `deskvoice/prompts.py` with real models, using what you saw in step 1.
   Add a few worked examples to `EXECUTOR_SYSTEM` if the model picks wrong actions.
3. **Windows accessibility tree** (big reliability win): add an element source using Windows UI
   Automation (e.g. `pywinauto` / `uiautomation`) so buttons and icons without text get names and ids.
   Merge with OCR elements in `screen.observe`. macOS: AX API; Linux: AT-SPI.
4. **OCR for more scripts:** RapidOCR/PaddleOCR have recognition models for Devanagari, Arabic,
   etc. Make the model path configurable in `RapidOcr`.
5. **Small on-screen overlay** showing "Listening..." / the current step / "Press Esc to stop"
   (e.g. a tiny always-on-top window), so users don't need the terminal.
6. **Wake word** ("Hey Desk") as an alternative to the hotkey (e.g. openWakeWord, offline).
7. **Packaging:** a Windows installer / `pipx` instructions; auto-start on login.
8. **Speed:** downscale screenshots before OCR, OCR only changed regions, cache plans for common tasks.

## 7. Known limitations (be honest in the README)
- Small local models are much weaker than Skydive's model: expect slower, less reliable runs
  on complex tasks. A bigger local model or a free API planner helps a lot.
- OCR only sees text, not icons; a vision model fixes that (`use_vision = true`).
- RapidOCR's default models read Latin script and Chinese; screens in Hindi, Arabic and other
  scripts need the vision model.
- Linux: X11 works; Wayland blocks synthetic input and screenshots for most apps.
- On Linux, pyautogui needs `python3-tk`, and the clipboard needs `xclip` or `xsel`.
