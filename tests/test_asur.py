"""Unit tests for ASUR tools, SQLite sessions, voice helpers, and ADK agent."""

from __future__ import annotations

import asyncio
import struct

import pytest
from google.adk.events.event import Event
from google.adk.sessions.base_session_service import GetSessionConfig
from google.genai import types

from ASUR.agent import build_asur_agent
from ASUR.session_store import SqliteSessionService
from ASUR.tools import (
    fetch_webpage,
    forget_memory,
    format_memories_for_prompt,
    get_current_datetime,
    get_system_status,
    launch_application,
    list_directory,
    open_url,
    read_text_file,
    recall_memories,
    remember_fact,
    run_shell_command,
    search_files,
    set_shell_confirm_handler,
    write_text_file,
)
from ASUR.voice import VoiceManager, clean_text_for_speech, compute_pcm16_rms


def test_memory_crud_and_prompt_formatting(
    tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    mem_file = tmp_path / "memory.json"
    monkeypatch.setenv("ASUR_MEMORY_FILE", str(mem_file))

    saved = remember_fact("User Name", "Tony", category="fact")
    assert saved["status"] == "saved"
    assert saved["key"] == "user_name"

    recalled = recall_memories(query="tony")
    assert recalled["count"] == 1
    assert recalled["memories"][0]["value"] == "Tony"

    prompt_text = format_memories_for_prompt()
    assert "user_name: Tony" in prompt_text

    deleted = forget_memory("user_name")
    assert deleted["status"] == "deleted"
    assert recall_memories()["count"] == 0


def test_file_tools_and_workspace_boundary(
    tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASUR_WORKSPACE", str(tmp_path))

    write_res = write_text_file("notes/todo.txt", "Line 1\nLine 2\n")
    assert write_res["status"] == "ok"

    read_res = read_text_file("notes/todo.txt", start_line=1, max_lines=10)
    assert read_res["status"] == "ok"
    assert "Line 2" in read_res["content"]

    list_res = list_directory("notes")
    assert list_res["status"] == "ok"
    assert any(entry["name"] == "todo.txt" for entry in list_res["entries"])

    search_res = search_files("Line 2")
    assert search_res["status"] == "ok"
    assert len(search_res["content_matches"]) == 1

    escape_res = read_text_file("../outside.txt")
    assert escape_res["status"] == "error"
    assert "outside workspace root" in escape_res["message"]


def test_shell_safety_and_confirmation(
    tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ASUR_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("ASUR_AUTO_APPROVE_SHELL", "false")
    monkeypatch.setenv("ASUR_ALLOW_HEADLESS_SHELL", "false")

    blocked = run_shell_command("rm -rf /")
    assert blocked["status"] == "blocked"

    set_shell_confirm_handler(lambda _cmd: False)
    declined = run_shell_command("echo hello")
    assert declined["status"] == "cancelled"

    set_shell_confirm_handler(lambda _cmd: True)
    approved = run_shell_command("echo asur_ok")
    assert approved["status"] == "ok"
    assert "asur_ok" in approved["stdout"]
    set_shell_confirm_handler(None)


def test_system_and_validation_tools() -> None:
    dt = get_current_datetime()
    assert dt["status"] == "ok"
    assert "iso" in dt

    sys_info = get_system_status()
    assert sys_info["status"] == "ok"
    assert sys_info["memory_total_gb"] > 0

    bad_url = open_url("ftp://example.com/file")
    assert bad_url["status"] == "error"

    bad_fetch = fetch_webpage("file:///etc/passwd")
    assert bad_fetch["status"] == "error"

    bad_app = launch_application("totally_unknown_app_xyz")
    assert bad_app["status"] == "error"


def test_agent_instantiation() -> None:
    agent = build_asur_agent(model="gemini-4-hydrogen")
    assert agent.name == "asur"
    assert len(agent.tools) >= 16


def test_sqlite_session_persistence(tmp_path: pytest.TempPathFactory) -> None:
    db_path = tmp_path / "sessions.db"

    async def _exercise() -> None:
        svc1 = SqliteSessionService(db_path)
        sess = await svc1.create_session(
            app_name="asur_app", user_id="u1", state={"topic": "ai"}
        )
        ev1 = Event(
            author="user",
            content=types.Content(
                role="user", parts=[types.Part.from_text(text="Hello ASUR")]
            ),
        )
        ev2 = Event(
            author="asur",
            content=types.Content(
                role="model", parts=[types.Part.from_text(text="Hello! Ready to help.")]
            ),
        )
        await svc1.append_event(sess, ev1)
        await svc1.append_event(sess, ev2)

        # Simulate process restart with a fresh service instance
        svc2 = SqliteSessionService(db_path)
        listed = await svc2.list_sessions(app_name="asur_app", user_id="u1")
        assert len(listed.sessions) == 1
        assert listed.sessions[0].id == sess.id

        loaded = await svc2.get_session(
            app_name="asur_app", user_id="u1", session_id=sess.id
        )
        assert loaded is not None
        assert loaded.state["topic"] == "ai"
        assert len(loaded.events) == 2
        assert loaded.events[1].content.parts[0].text == "Hello! Ready to help."

        recent = await svc2.get_session(
            app_name="asur_app",
            user_id="u1",
            session_id=sess.id,
            config=GetSessionConfig(num_recent_events=1),
        )
        assert recent is not None
        assert len(recent.events) == 1

        await svc2.delete_session(app_name="asur_app", user_id="u1", session_id=sess.id)
        assert (
            await svc2.get_session(
                app_name="asur_app", user_id="u1", session_id=sess.id
            )
            is None
        )

    asyncio.run(_exercise())


def test_voice_helpers_and_tts_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = "**Hello** [User](https://example.com)! Check `main.py`.\n```py\nx=1\n```"
    cleaned = clean_text_for_speech(raw)
    assert "**" not in cleaned
    assert "https://example.com" not in cleaned
    assert "Hello User! Check main.py." in cleaned

    silence_pcm = struct.pack("<4h", 0, 0, 0, 0)
    loud_pcm = struct.pack("<4h", 1000, -1000, 1000, -1000)
    assert compute_pcm16_rms(silence_pcm) == 0.0
    assert compute_pcm16_rms(loud_pcm) == 1000.0

    vm = VoiceManager(tts_engine="gemini")
    called = {"offline": False}
    monkeypatch.setattr(vm, "_speak_gemini", lambda _txt: False)
    monkeypatch.setattr(
        vm,
        "_speak_offline",
        lambda _txt: called.__setitem__("offline", True) or True,
    )
    assert vm.speak("Namaste! Kaise ho?") is True
    assert called["offline"] is True
