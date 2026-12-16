"""Voice in, voice out: everything runs offline on your machine.

- Recording stops by itself when you stop talking (energy-based silence detection).
- faster-whisper detects the language, transcribes, and translates to English.
- pyttsx3 speaks replies with the voices installed on your OS.
- A global hotkey (default Ctrl+Alt+Space) starts listening from any app.
"""

from __future__ import annotations

import threading

import numpy as np

SAMPLE_RATE = 16000


class SilenceDetector:
    """Decides when a spoken command has ended.

    The first ``calibrate_seconds`` of audio measure background noise; speech is
    anything clearly louder. Recording ends after ``silence_seconds`` of quiet
    following speech, or after ``max_seconds``, or if nobody speaks for
    ``no_speech_seconds``.
    """

    def __init__(self, sample_rate: int = SAMPLE_RATE, silence_seconds: float = 1.2,
                 max_seconds: float = 30.0, no_speech_seconds: float = 8.0,
                 calibrate_seconds: float = 0.3, min_threshold: float = 0.01):
        self.sr = sample_rate
        self.silence_seconds = silence_seconds
        self.max_seconds = max_seconds
        self.no_speech_seconds = no_speech_seconds
        self.calibrate_seconds = calibrate_seconds
        self.min_threshold = min_threshold
        self.total = 0
        self.quiet = 0
        self.heard_speech = False
        self._noise: list[float] = []
        self.threshold: float | None = None

    def feed(self, chunk: np.ndarray) -> bool:
        """Add audio; return True when the command is finished."""
        chunk = np.asarray(chunk, dtype=np.float32).reshape(-1)
        n = len(chunk)
        self.total += n
        rms = float(np.sqrt(np.mean(chunk ** 2))) if n else 0.0

        if self.threshold is None:
            self._noise.append(rms)
            if self.total >= self.calibrate_seconds * self.sr:
                self.threshold = max(self.min_threshold, 3.0 * float(np.mean(self._noise)))
            return False

        if rms > self.threshold:
            self.heard_speech = True
            self.quiet = 0
        else:
            self.quiet += n

        if self.total >= self.max_seconds * self.sr:
            return True
        if self.heard_speech and self.quiet >= self.silence_seconds * self.sr:
            return True
        if not self.heard_speech and self.total >= self.no_speech_seconds * self.sr:
            return True
        return False


def record_command(detector: SilenceDetector | None = None) -> np.ndarray:
    """Record from the default microphone until the speaker pauses."""
    import queue

    import sounddevice as sd

    detector = detector or SilenceDetector()
    q: queue.Queue = queue.Queue()

    def callback(indata, frames, time_info, status):
        q.put(indata[:, 0].copy())

    chunks = []
    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                        blocksize=int(SAMPLE_RATE * 0.05), callback=callback):
        while True:
            chunk = q.get()
            chunks.append(chunk)
            if detector.feed(chunk):
                break
    audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    return audio if detector.heard_speech else np.zeros(0, dtype=np.float32)


class Transcriber:
    """Speech to text in ~100 languages with faster-whisper (downloads the model once).

    Model sizes: "base" (fast, weaker), "small" (good default), "medium" (better
    for Indian and other non-English languages), "large-v3" (best, needs a strong PC).
    """

    def __init__(self, model_size: str = "small", device: str = "auto",
                 compute_type: str = "int8"):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(model_size, device=device, compute_type=compute_type)

    def transcribe(self, audio: np.ndarray) -> tuple[str, str]:
        segments, info = self.model.transcribe(audio, vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip(), info.language

    def translate(self, audio: np.ndarray) -> str:
        segments, _ = self.model.transcribe(audio, task="translate", vad_filter=True)
        return " ".join(s.text.strip() for s in segments).strip()


class Speaker:
    """Offline text-to-speech using the voices installed on the OS."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._engine = None
        if enabled:
            try:
                import pyttsx3
                self._engine = pyttsx3.init()
            except Exception as e:  # no TTS on this system: print only
                print(f"[voice] text-to-speech unavailable ({e}); replies will be printed")
                self.enabled = False

    def say(self, text: str, language: str | None = None) -> None:
        print(f"DeskVoice: {text}")
        if not (self.enabled and self._engine and text):
            return
        if language:
            self._pick_voice(language)
        try:
            self._engine.say(text)
            self._engine.runAndWait()
        except Exception as e:
            print(f"[voice] could not speak ({e})")

    def _pick_voice(self, language: str) -> None:
        lang = language.lower()
        for v in self._engine.getProperty("voices") or []:
            tags = " ".join(str(x) for x in (getattr(v, "languages", []) or []))
            tags = (tags + " " + str(v.id) + " " + str(v.name)).lower()
            if f"{lang}_" in tags or f"{lang}-" in tags or f"/{lang}" in tags:
                self._engine.setProperty("voice", v.id)
                return


def to_pynput_hotkey(hotkey: str) -> str:
    """'ctrl+alt+space' -> '<ctrl>+<alt>+<space>' (pynput's format)."""
    aliases = {"win": "cmd", "command": "cmd", "control": "ctrl", "option": "alt"}
    parts = []
    for p in hotkey.lower().replace(" ", "").split("+"):
        if not p:
            continue
        p = aliases.get(p, p)
        parts.append(p if len(p) == 1 else f"<{p}>")
    return "+".join(parts)


class HotkeyListener:
    """Calls ``on_trigger`` whenever the global hotkey is pressed, from any app."""

    def __init__(self, hotkey: str, on_trigger):
        self.hotkey = to_pynput_hotkey(hotkey)
        self.on_trigger = on_trigger
        self.triggered = threading.Event()
        self._listener = None

    def start(self) -> None:
        from pynput import keyboard

        def fire():
            self.triggered.set()
            self.on_trigger()

        self._listener = keyboard.GlobalHotKeys({self.hotkey: fire})
        self._listener.daemon = True
        self._listener.start()

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
