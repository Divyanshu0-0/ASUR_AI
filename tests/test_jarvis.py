"""Unit tests for JARVIS tools and ADK agent wiring."""

from __future__ import annotations

import pytest

from ASUR.agent import build_jarvis_agent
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


def test_memory_crud_and_prompt_formatting(
    tmp_path: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    mem_file = tmp_path / "memory.json"
    monkeypatch.setenv("JARVIS_MEMORY_FILE", str(mem_file))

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
    monkeypatch.setenv("JARVIS_WORKSPACE", str(tmp_path))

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
    monkeypatch.setenv("JARVIS_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("JARVIS_AUTO_APPROVE_SHELL", "false")
    monkeypatch.setenv("JARVIS_ALLOW_HEADLESS_SHELL", "false")

    blocked = run_shell_command("rm -rf /")
    assert blocked["status"] == "blocked"

    set_shell_confirm_handler(lambda _cmd: False)
    declined = run_shell_command("echo hello")
    assert declined["status"] == "cancelled"

    set_shell_confirm_handler(lambda _cmd: True)
    approved = run_shell_command("echo jarvis_ok")
    assert approved["status"] == "ok"
    assert "jarvis_ok" in approved["stdout"]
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
    agent = build_jarvis_agent(model="gemini-2.5-flash")
    assert agent.name == "jarvis"
    assert len(agent.tools) >= 16
