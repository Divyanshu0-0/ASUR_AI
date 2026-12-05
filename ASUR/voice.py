"""Multilingual Gemini TTS (with offline fallback) and auto-stop mic capture."""

from __future__ import annotations

import base64
import collections
import io
import math
import os
import re
import struct
import sys
import threading
import time
import wave
from typing import Any


def clean_text_for_speech(text: str, max_chars: int = 1600) -> str:
    """Strip markdown formatting so replies sound natural when spoken aloud."""
    cleaned = re.sub(r"```[\s\S]*?```", " (code block omitted) ", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"[*_~#>]+", "", cleaned)
    cleaned = re.sub(r"^\s*[-+]\s+", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rsplit(" ", 1)[0] + "."
    return cleaned


def compute_pcm16_rms(pcm_bytes: bytes) -> float:
    """Compute root-mean-square amplitude for 16-bit little-endian PCM bytes."""
    sample_count = len(pcm_bytes) // 2
    if sample_count == 0:
        return 0.0
    samples = struct.unpack(f"<{sample_count}h", pcm_bytes[: sample_count * 2])
    mean_square = sum(s * s for s in samples) / sample_count
    return math.sqrt(mean_square)


def _frames_to_wav(frames: list[bytes], sample_rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"".join(frames))
    return buf.getvalue()


def _play_wav_bytes(wav_bytes: bytes) -> bool:
    """Play in-memory WAV bytes using Windows winsound or sounddevice fallback."""
    if sys.platform.startswith("win"):
        try:
            import winsound

            winsound.PlaySound(wav_bytes, winsound.SND_MEMORY)
            return True
        except Exception:
            pass

    try:
        import sounddevice as sd

        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            rate = wf.getframerate()
            channels = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
        samples = struct.unpack(f"<{len(raw) // 2}h", raw)
        sd.play(list(samples), samplerate=rate, mapping=[1] if channels == 1 else None)
        sd.wait()
        return True
    except Exception:
        return False


class VoiceManager:
    """Handles Gemini multilingual TTS (with pyttsx3 fallback) and mic capture."""

    def __init__(
        self,
        tts_engine: str = "gemini",
        tts_model: str = "gemini-3.8-flash-lite-tts",
        tts_voice: str = "Kore",
        tts_rate: int = 185,
        sample_rate: int = 16000,
        silence_threshold: int = 450,
        silence_duration_sec: float = 1.4,
    ) -> None:
        self.tts_engine = tts_engine
        self.tts_model = tts_model
        self.tts_voice = tts_voice
        self.tts_rate = tts_rate
        self.sample_rate = sample_rate
        self.silence_threshold = silence_threshold
        self.silence_duration_sec = silence_duration_sec
        self._tts_lock = threading.Lock()
        self._genai_client: Any = None

    def is_microphone_available(self) -> bool:
        """Return True if sounddevice can access a recording device."""
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            return any(d.get("max_input_channels", 0) > 0 for d in devices)
        except Exception:
            return False

    def _get_genai_client(self) -> Any:
        if self._genai_client is None:
            from google import genai

            self._genai_client = genai.Client(http_options={"api_version": "v1beta"})
        return self._genai_client

    def _speak_gemini(self, clean_text: str) -> bool:
        if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
            return False
        try:
            client = self._get_genai_client()
            interaction = client.interactions.create(
                model=self.tts_model,
                input=[
                    {
                        "type": "user_input",
                        "content": [
                            {
                                "type": "text",
                                "text": clean_text,
                                "annotations": [
                                    {
                                        "type": "speech_metadata",
                                        "style": "calm, clear, and helpful",
                                    }
                                ],
                            }
                        ],
                    }
                ],
                response_format={"type": "audio"},
                generation_config={
                    "speech_config": [{"voice": self.tts_voice}],
                },
            )
            audio = getattr(interaction, "output_audio", None)
            if not audio or not getattr(audio, "data", None):
                return False
            wav_bytes = base64.b64decode(audio.data)
            return _play_wav_bytes(wav_bytes)
        except Exception:
            return False

    def _speak_offline(self, clean_text: str) -> bool:
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.setProperty("rate", self.tts_rate)
            engine.say(clean_text)
            engine.runAndWait()
            engine.stop()
            return True
        except Exception:
            return False

    def speak(self, text: str) -> bool:
        """Speak text aloud using Gemini TTS (with offline pyttsx3 fallback)."""
        clean = clean_text_for_speech(text)
        if not clean:
            return False

        with self._tts_lock:
            if self.tts_engine == "gemini" and self._speak_gemini(clean):
                return True
            return self._speak_offline(clean)

    def record_auto_stop(
        self,
        wait_for_speech_sec: float = 7.0,
        max_record_sec: float = 30.0,
    ) -> bytes | None:
        """Record 16kHz mono WAV and automatically stop after trailing silence."""
        try:
            import sounddevice as sd
        except ImportError:
            return None

        chunk_sec = 0.1
        blocksize = max(160, int(self.sample_rate * chunk_sec))
        preroll: collections.deque[bytes] = collections.deque(maxlen=3)
        frames: list[bytes] = []
        heard_speech = False
        silent_chunks = 0
        needed_silent_chunks = max(3, int(self.silence_duration_sec / chunk_sec))
        done_event = threading.Event()
        start_time = time.monotonic()

        def _callback(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
            nonlocal heard_speech, silent_chunks
            if done_event.is_set():
                return

            raw = bytes(indata)
            rms = compute_pcm16_rms(raw)
            elapsed = time.monotonic() - start_time

            if not heard_speech:
                preroll.append(raw)
                if rms >= self.silence_threshold:
                    heard_speech = True
                    frames.extend(preroll)
                    silent_chunks = 0
                elif elapsed >= wait_for_speech_sec:
                    done_event.set()
            else:
                frames.append(raw)
                if rms < self.silence_threshold:
                    silent_chunks += 1
                    if silent_chunks >= needed_silent_chunks:
                        done_event.set()
                else:
                    silent_chunks = 0

                if elapsed >= max_record_sec:
                    done_event.set()

        try:
            with sd.RawInputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="int16",
                blocksize=blocksize,
                callback=_callback,
            ):
                print("🎙️  Listening (auto-stop on silence)...", flush=True)
                while not done_event.is_set():
                    time.sleep(0.05)
        except Exception:
            return None

        if not heard_speech or not frames:
            return None
        return _frames_to_wav(frames, self.sample_rate)

    def record_push_to_talk(self) -> bytes | None:
        """Record 16kHz mono PCM WAV from the default microphone until Enter is pressed."""
        try:
            import sounddevice as sd
        except ImportError:
            return None

        frames: list[bytes] = []
        stop_event = threading.Event()

        def _callback(indata: Any, _frames: int, _time: Any, _status: Any) -> None:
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
        return _frames_to_wav(frames, self.sample_rate)

    def record_voice(self, auto_stop: bool = True) -> bytes | None:
        """Record audio using auto-stop silence detection or manual Enter stop."""
        if auto_stop:
            return self.record_auto_stop()
        return self.record_push_to_talk()
