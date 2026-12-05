"""Configuration for the ASUR AI agent."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class AsurConfig:
    """Runtime settings loaded from environment variables."""

    model: str
    search_model: str
    workspace_root: Path
    memory_file: Path
    session_db: Path
    auto_approve_shell: bool
    allow_headless_shell: bool
    tts_engine: str
    tts_model: str
    tts_voice: str
    tts_rate: int
    voice_sample_rate: int
    silence_threshold: int
    silence_duration_sec: float

    @classmethod
    def from_env(cls) -> "AsurConfig":
        workspace_env = os.getenv("ASUR_WORKSPACE")
        workspace_root = (
            Path(workspace_env).expanduser().resolve()
            if workspace_env
            else PROJECT_ROOT
        )
        memory_env = os.getenv("ASUR_MEMORY_FILE")
        memory_file = (
            Path(memory_env).expanduser().resolve()
            if memory_env
            else PROJECT_ROOT / "data" / "memory.json"
        )
        session_env = os.getenv("ASUR_SESSION_DB")
        session_db = (
            Path(session_env).expanduser().resolve()
            if session_env
            else PROJECT_ROOT / "data" / "sessions.db"
        )
        model = os.getenv("ASUR_MODEL", "gemini-4-hydrogen")
        search_model = os.getenv("ASUR_SEARCH_MODEL", model)
        tts_engine = os.getenv("ASUR_TTS_ENGINE", "gemini").strip().lower()
        if tts_engine not in {"gemini", "offline"}:
            tts_engine = "gemini"
        return cls(
            model=model,
            search_model=search_model,
            workspace_root=workspace_root,
            memory_file=memory_file,
            session_db=session_db,
            auto_approve_shell=_env_bool("ASUR_AUTO_APPROVE_SHELL", False),
            allow_headless_shell=_env_bool("ASUR_ALLOW_HEADLESS_SHELL", False),
            tts_engine=tts_engine,
            tts_model=os.getenv("ASUR_TTS_MODEL", "gemini-3.8-flash-lite-tts"),
            tts_voice=os.getenv("ASUR_TTS_VOICE", "Kore"),
            tts_rate=int(os.getenv("ASUR_TTS_RATE", "185")),
            voice_sample_rate=int(os.getenv("ASUR_VOICE_SAMPLE_RATE", "16000")),
            silence_threshold=int(os.getenv("ASUR_SILENCE_THRESHOLD", "450")),
            silence_duration_sec=float(os.getenv("ASUR_SILENCE_DURATION", "1.4")),
        )


def get_config() -> AsurConfig:
    """Return the active ASUR configuration."""
    return AsurConfig.from_env()
