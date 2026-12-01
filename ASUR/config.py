"""Configuration for the JARVIS AI agent."""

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
class JarvisConfig:
    """Runtime settings loaded from environment variables."""

    model: str
    search_model: str
    workspace_root: Path
    memory_file: Path
    auto_approve_shell: bool
    allow_headless_shell: bool
    tts_rate: int
    voice_sample_rate: int

    @classmethod
    def from_env(cls) -> "JarvisConfig":
        workspace_env = os.getenv("JARVIS_WORKSPACE")
        workspace_root = (
            Path(workspace_env).expanduser().resolve()
            if workspace_env
            else PROJECT_ROOT
        )
        memory_env = os.getenv("JARVIS_MEMORY_FILE")
        memory_file = (
            Path(memory_env).expanduser().resolve()
            if memory_env
            else PROJECT_ROOT / "data" / "memory.json"
        )
        model = os.getenv("JARVIS_MODEL", "gemini-2.5-flash")
        search_model = os.getenv("JARVIS_SEARCH_MODEL", model)
        return cls(
            model=model,
            search_model=search_model,
            workspace_root=workspace_root,
            memory_file=memory_file,
            auto_approve_shell=_env_bool("JARVIS_AUTO_APPROVE_SHELL", False),
            allow_headless_shell=_env_bool("JARVIS_ALLOW_HEADLESS_SHELL", False),
            tts_rate=int(os.getenv("JARVIS_TTS_RATE", "185")),
            voice_sample_rate=int(os.getenv("JARVIS_VOICE_SAMPLE_RATE", "16000")),
        )


def get_config() -> JarvisConfig:
    """Return the active JARVIS configuration."""
    return JarvisConfig.from_env()
