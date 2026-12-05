"""Interactive Rich terminal CLI with persistent SQLite sessions and Gemini voice."""

from __future__ import annotations

import asyncio
from datetime import datetime
import os
import uuid

from google.adk.runners import Runner
from google.genai import types
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.status import Status
from rich.table import Table

from ASUR.agent import build_asur_agent
from ASUR.config import PROJECT_ROOT, get_config
from ASUR.session_store import SqliteSessionService
from ASUR.tools import get_system_status, recall_memories, set_shell_confirm_handler
from ASUR.voice import VoiceManager

APP_NAME = "asur_app"
USER_ID = "local_user"

console = Console()


def _confirm_shell_prompt(command: str) -> bool:
    """Ask the user in the terminal before running a shell command."""
    console.print(
        Panel(
            f"[bold yellow]{command}[/bold yellow]",
            title="Shell Command Confirmation",
            border_style="yellow",
        )
    )
    answer = console.input("[bold yellow]Execute this command? [y/N]: [/bold yellow]")
    return answer.strip().lower() in {"y", "yes"}


def _print_banner(
    model_name: str,
    session_id: str,
    event_count: int,
    voice_on: bool,
    speak_on: bool,
    voice_mgr: VoiceManager,
) -> None:
    cfg = get_config()
    session_label = (
        f"[cyan]{session_id[:8]}[/cyan] ({event_count} saved events)"
        if event_count > 0
        else f"[cyan]{session_id[:8]}[/cyan] (new)"
    )
    tts_label = (
        f"Gemini ({voice_mgr.tts_voice})"
        if voice_mgr.tts_engine == "gemini"
        else "Offline (pyttsx3)"
    )
    banner = (
        f"[bold cyan]A.S.U.R.[/bold cyan]  |  Model: [green]{model_name}[/green]  |  "
        f"Session: {session_label}\n"
        f"Workspace: [dim]{cfg.workspace_root}[/dim]\n"
        f"Voice Input: [magenta]{'ON' if voice_on else 'OFF'}[/magenta]  |  "
        f"Spoken Replies: [magenta]{'ON' if speak_on else 'OFF'}[/magenta]  |  "
        f"TTS: [blue]{tts_label}[/blue]\n"
        "Type a message, or use [bold]/help[/bold], [bold]/mic[/bold], "
        "[bold]/voice[/bold], [bold]/speak[/bold], [bold]/sessions[/bold], [bold]/exit[/bold]."
    )
    console.print(Panel(banner, border_style="cyan", title="System Online"))


def _print_help() -> None:
    table = Table(title="ASUR Commands", border_style="cyan")
    table.add_column("Command", style="bold cyan")
    table.add_column("Description")
    rows = [
        ("/mic [manual]", "Record voice (auto-stops on silence, or 'manual' for Enter-stop)"),
        ("/voice", "Toggle full voice mode (auto-stop mic + spoken TTS replies)"),
        ("/speak", "Toggle spoken TTS replies for text prompts"),
        ("/tts <gemini|offline>", "Switch spoken voice engine"),
        ("/voice-name <name>", "Set Gemini TTS voice (e.g. Kore, Puck, Charon, Fenrir)"),
        ("/memory", "Show all saved long-term memories"),
        ("/sessions", "List saved chat sessions from SQLite"),
        ("/resume <id>", "Resume a saved session by ID prefix"),
        ("/clear or /new", "Start a new persistent session (keeps old ones)"),
        ("/status", "Show local PC CPU, RAM, disk, and battery status"),
        ("/model <name>", "Switch Gemini model (e.g., /model gemini-4-neon)"),
        ("/help", "Show this command list"),
        ("/exit", "Shut down ASUR"),
    ]
    for cmd, desc in rows:
        table.add_row(cmd, desc)
    console.print(table)


def _print_memories() -> None:
    res = recall_memories()
    memories = res.get("memories", [])
    if not memories:
        console.print("[dim]No long-term memories saved yet.[/dim]")
        return
    table = Table(title=f"Saved Memories ({len(memories)})", border_style="magenta")
    table.add_column("Key", style="bold cyan")
    table.add_column("Category", style="green")
    table.add_column("Value")
    for item in memories:
        table.add_row(
            str(item.get("key", "")),
            str(item.get("category", "")),
            str(item.get("value", "")),
        )
    console.print(table)


async def _print_sessions(
    session_service: SqliteSessionService, active_session_id: str
) -> None:
    listed = await session_service.list_sessions(app_name=APP_NAME, user_id=USER_ID)
    sessions = listed.sessions
    if not sessions:
        console.print("[dim]No saved sessions yet.[/dim]")
        return
    table = Table(title=f"Saved Sessions ({len(sessions)})", border_style="blue")
    table.add_column("ID", style="bold cyan")
    table.add_column("Events", justify="right")
    table.add_column("Last Active")
    table.add_column("Status")
    for sess in reversed(sessions):
        cnt = session_service.count_events(
            app_name=APP_NAME, user_id=USER_ID, session_id=sess.id
        )
        ts = datetime.fromtimestamp(sess.last_update_time).strftime("%Y-%m-%d %H:%M")
        status = "[green]ACTIVE[/green]" if sess.id == active_session_id else ""
        table.add_row(sess.id[:8], str(cnt), ts, status)
    console.print(table)


def _has_api_key() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


async def _init_or_resume_session(session_service: SqliteSessionService) -> tuple[str, int]:
    listed = await session_service.list_sessions(app_name=APP_NAME, user_id=USER_ID)
    if listed.sessions:
        latest = listed.sessions[-1]
        cnt = session_service.count_events(
            app_name=APP_NAME, user_id=USER_ID, session_id=latest.id
        )
        return latest.id, cnt
    created = await session_service.create_session(app_name=APP_NAME, user_id=USER_ID)
    return created.id, 0


async def _run_turn(
    runner: Runner,
    session_id: str,
    content: types.Content,
    status: Status | None = None,
) -> str:
    """Send a message to the ADK runner and collect the final text response."""
    final_parts: list[str] = []
    async for event in runner.run_async(
        user_id=USER_ID,
        session_id=session_id,
        new_message=content,
    ):
        if status is not None and event.content and event.content.parts:
            for part in event.content.parts:
                fn_call = getattr(part, "function_call", None)
                if fn_call and getattr(fn_call, "name", None):
                    status.update(f"[cyan]ASUR is using {fn_call.name}...[/cyan]")
        if event.content and event.content.parts and event.author == "asur":
            text_chunks = [
                part.text
                for part in event.content.parts
                if getattr(part, "text", None) and not getattr(part, "thought", False)
            ]
            if text_chunks and event.is_final_response():
                final_parts.extend(text_chunks)
    return "\n".join(final_parts).strip()


async def run_cli() -> None:
    """Launch the interactive ASUR CLI."""
    cfg = get_config()
    if not _has_api_key():
        console.print(
            Panel(
                "Missing [bold red]GEMINI_API_KEY[/bold red] (or GOOGLE_API_KEY).\n\n"
                f"1. Copy [cyan]{PROJECT_ROOT / '.env.example'}[/cyan] to "
                f"[cyan]{PROJECT_ROOT / '.env'}[/cyan]\n"
                "2. Add your API key from https://aistudio.google.com/apikey\n"
                "3. Re-run [bold]python main.py[/bold]",
                title="Setup Required",
                border_style="red",
            )
        )
        return

    set_shell_confirm_handler(_confirm_shell_prompt)
    voice = VoiceManager(
        tts_engine=cfg.tts_engine,
        tts_model=cfg.tts_model,
        tts_voice=cfg.tts_voice,
        tts_rate=cfg.tts_rate,
        sample_rate=cfg.voice_sample_rate,
        silence_threshold=cfg.silence_threshold,
        silence_duration_sec=cfg.silence_duration_sec,
    )
    voice_mode = False
    speak_replies = False
    current_model = cfg.model

    session_service = SqliteSessionService(cfg.session_db)
    session_id, event_count = await _init_or_resume_session(session_service)
    runner = Runner(
        app_name=APP_NAME,
        agent=build_asur_agent(current_model),
        session_service=session_service,
        auto_create_session=True,
    )

    _print_banner(
        current_model, session_id, event_count, voice_mode, speak_replies, voice
    )

    while True:
        try:
            if voice_mode:
                user_text = console.input(
                    "[bold magenta]Voice Mode[/bold magenta] ([Enter]=speak, or type /command): "
                ).strip()
            else:
                user_text = console.input("[bold green]You[/bold green] > ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[cyan]ASUR signing off.[/cyan]")
            break

        content_msg: types.Content | None = None

        if voice_mode and not user_text:
            wav_bytes = voice.record_voice(auto_stop=True)
            if not wav_bytes:
                console.print("[red]No speech detected or microphone unavailable.[/red]")
                continue
            content_msg = types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text="Listen to my voice request and respond concisely as ASUR."
                    ),
                    types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                ],
            )
        elif not user_text:
            continue
        elif user_text.startswith("/"):
            parts = user_text.split(maxsplit=1)
            cmd = parts[0].lower()
            arg = parts[1].strip() if len(parts) > 1 else ""

            if cmd in {"/exit", "/quit"}:
                console.print("[cyan]ASUR signing off, sir.[/cyan]")
                break
            if cmd == "/help":
                _print_help()
                continue
            if cmd == "/memory":
                _print_memories()
                continue
            if cmd == "/sessions":
                await _print_sessions(session_service, session_id)
                continue
            if cmd == "/resume":
                if not arg:
                    console.print("[yellow]Usage: /resume <session_id_prefix>[/yellow]")
                    continue
                listed = await session_service.list_sessions(
                    app_name=APP_NAME, user_id=USER_ID
                )
                matches = [s for s in listed.sessions if s.id.startswith(arg)]
                if not matches:
                    console.print(f"[red]No session found matching '{arg}'.[/red]")
                    continue
                session_id = matches[-1].id
                cnt = session_service.count_events(
                    app_name=APP_NAME, user_id=USER_ID, session_id=session_id
                )
                console.print(
                    f"[green]Resumed session {session_id[:8]} ({cnt} events).[/green]"
                )
                continue
            if cmd == "/status":
                console.print(get_system_status())
                continue
            if cmd == "/speak":
                speak_replies = not speak_replies
                console.print(
                    f"[magenta]Spoken replies {'enabled' if speak_replies else 'disabled'}.[/magenta]"
                )
                continue
            if cmd == "/tts":
                engine = arg.lower()
                if engine not in {"gemini", "offline"}:
                    console.print("[yellow]Usage: /tts gemini OR /tts offline[/yellow]")
                    continue
                voice.tts_engine = engine
                console.print(f"[blue]TTS engine set to {engine}.[/blue]")
                continue
            if cmd == "/voice-name":
                if not arg:
                    console.print(f"Current Gemini TTS voice: [blue]{voice.tts_voice}[/blue]")
                    continue
                voice.tts_voice = arg
                console.print(f"[blue]Gemini TTS voice set to {arg}.[/blue]")
                continue
            if cmd == "/voice":
                if not voice_mode and not voice.is_microphone_available():
                    console.print(
                        "[red]No microphone detected. Keeping text mode (you can still use /speak).[/red]"
                    )
                    continue
                voice_mode = not voice_mode
                speak_replies = voice_mode
                console.print(
                    f"[magenta]Full voice mode {'enabled' if voice_mode else 'disabled'}.[/magenta]"
                )
                continue
            if cmd == "/mic":
                if not voice.is_microphone_available():
                    console.print("[red]No microphone detected.[/red]")
                    continue
                manual_mode = arg.lower() == "manual"
                wav_bytes = voice.record_voice(auto_stop=not manual_mode)
                if not wav_bytes:
                    console.print("[red]No speech detected.[/red]")
                    continue
                content_msg = types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text="Listen to my voice request and respond concisely as ASUR."
                        ),
                        types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                    ],
                )
            elif cmd in {"/clear", "/new"}:
                created = await session_service.create_session(
                    app_name=APP_NAME, user_id=USER_ID, session_id=str(uuid.uuid4())
                )
                session_id = created.id
                console.print(
                    f"[cyan]Started new session {session_id[:8]} (previous sessions saved).[/cyan]"
                )
                continue
            elif cmd == "/model":
                if not arg:
                    console.print(f"Current model: [green]{current_model}[/green]")
                    continue
                current_model = arg
                runner = Runner(
                    app_name=APP_NAME,
                    agent=build_asur_agent(current_model),
                    session_service=session_service,
                    auto_create_session=True,
                )
                console.print(f"[green]Switched model to {current_model}.[/green]")
                continue
            else:
                console.print(f"[red]Unknown command '{cmd}'. Try /help.[/red]")
                continue
        else:
            if user_text.lower() in {"exit", "quit"}:
                console.print("[cyan]ASUR signing off, sir.[/cyan]")
                break
            content_msg = types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_text)],
            )

        if content_msg is None:
            continue

        try:
            with console.status("[cyan]ASUR is thinking...[/cyan]", spinner="dots") as status:
                reply = await _run_turn(runner, session_id, content_msg, status=status)
        except Exception as exc:
            console.print(f"[bold red]Error:[/bold red] {exc}")
            continue

        if not reply:
            reply = "(No text response returned.)"

        console.print(
            Panel(Markdown(reply), title="ASUR", border_style="cyan")
        )
        if speak_replies:
            with console.status("[magenta]Speaking...[/magenta]", spinner="dots"):
                voice.speak(reply)


def main() -> None:
    """Synchronous CLI entrypoint."""
    asyncio.run(run_cli())
