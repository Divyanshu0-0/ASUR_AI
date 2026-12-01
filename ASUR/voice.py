"""Optional voice output (TTS) and push-to-talk audio recording (STT via Gemini)."""

from __future__ import annotations

import io
import threading
import wave
from typing import Any


class VoiceManager:
    """Handles optional text-to-speech and microphone audio capture."""

    def __init__(self, tts_rate: int = 185, sample_rate: int = 16000) -> None:
        self.tts_rate = tts_rate
        self.sample_rate = sample_rate
        self._tts_lock = threading.Lock()

    def is_microphone_available(self) -> bool:
        """Return True if sounddevice can access a recording device."""
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            return any(d.get("max_input_channels", 0) > 0 for d in devices)
        except Exception:
            return False

    def speak(self, text: str) -> bool:
        """Speak text aloud using Windows SAPI / pyttsx3. Returns True on success."""
        clean = text.strip()
        if not clean:
            return False

        with self._tts_lock:
            try:
                import pyttsx3

                engine = pyttsx3.init()
                engine.setProperty("rate", self.tts_rate)
                engine.say(clean)
                engine.runAndWait()
                engine.stop()
                return True
            except Exception:
                return False

    def record_push_to_talk(self) -> bytes | None:
        """Record 16kHz mono PCM WAV from the default microphone until Enter is pressed."""
        try:
            import sounddevice as sd
        except ImportError:
            return None

        frames: list[bytes] = []
        stop_event = threading.Event()

        def _callback(indata: Any, _frames: int, _time: Any, status: Any) -> None:
            if not stop_event.is_set():
                frames.append(bytes(indata))

        try:
            with sd.RawInputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
                callback=_callback,
            ):
                input("🎙️  Listening... Press [Enter] when finished speaking: ")
                stop_event.set()
        except Exception:
            return None

        if not frames:
            return None

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)  # 16-bit PCM
            wf.setframerate(self.sample_rate)
            wf.writeframes(b"".join(frames))
        return buf.getvalue()
