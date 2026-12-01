"""Interactive Rich terminal CLI and optional voice loop for JARVIS."""

from __future__ import annotations

import asyncio
import os
import uuid

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from ASUR.agent import build_jarvis_agent
from ASUR.config import PROJECT_ROOT, get_config
from ASUR.tools import get_system_status, recall_memories, set_shell_confirm_handler
from ASUR.voice import VoiceManager

APP_NAME = "jarvis_app"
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


def _print_banner(model_name: str, voice_on: bool, speak_on: bool) -> None:
    cfg = get_config()
    banner = (
        f"[bold cyan]J.A.R.V.I.S.[/bold cyan]  |  Model: [green]{model_name}[/green]\n"
        f"Workspace: [dim]{cfg.workspace_root}[/dim]\n"
        f"Voice Input: [magenta]{'ON' if voice_on else 'OFF'}[/magenta]  |  "
        f"Spoken Replies: [magenta]{'ON' if speak_on else 'OFF'}[/magenta]\n"
        "Type a message, or use [bold]/help[/bold], [bold]/mic[/bold], "
        "[bold]/voice[/bold], [bold]/speak[/bold], [bold]/memory[/bold], [bold]/exit[/bold]."
    )
    console.print(Panel(banner, border_style="cyan", title="System Online"))


def _print_help() -> None:
    table = Table(title="JARVIS Commands", border_style="cyan")
    table.add_column("Command", style="bold cyan")
    table.add_column("Description")
    rows = [
        ("/mic", "Record one push-to-talk voice command and send it to JARVIS"),
        ("/voice", "Toggle full voice mode (mic input + spoken TTS replies)"),
        ("/speak", "Toggle spoken TTS replies for text prompts"),
        ("/memory", "Show all saved long-term memories"),
        ("/status", "Display local PC CPU, RAM, disk, and battery status"),
        ("/model <name>", "Switch Gemini model (e.g., /model gemini-2.5-pro)"),
        ("/clear", "Start a fresh conversation session"),
        ("/help", "Show this command list"),
        ("/exit", "Shut down JARVIS"),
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


def _has_api_key() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))


async def _run_turn(
    runner: Runner,
    session_id: str,
    content: types.Content,
) -> str:
    """Send a message to the ADK runner and collect the final text response."""
    final_parts: list[str] = []
    async for event in runner.run_async(
        user_id=USER_ID,
        session_id=session_id,
        new_message=content,
    ):
        if event.content and event.content.parts and event.author == "jarvis":
            text_chunks = [
                part.text
                for part in event.content.parts
                if getattr(part, "text", None) and not getattr(part, "thought", False)
            ]
            if text_chunks and event.is_final_response():
                final_parts.extend(text_chunks)
    return "\n".join(final_parts).strip()


async def run_cli() -> None:
    """Launch the interactive JARVIS CLI."""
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
    voice = VoiceManager(tts_rate=cfg.tts_rate, sample_rate=cfg.voice_sample_rate)
    voice_mode = False
    speak_replies = False
    current_model = cfg.model

    session_service = InMemorySessionService()
    session_id = str(uuid.uuid4())
    runner = Runner(
        app_name=APP_NAME,
        agent=build_jarvis_agent(current_model),
        session_service=session_service,
        auto_create_session=True,
    )

    _print_banner(current_model, voice_mode, speak_replies)

    while True:
        try:
            if voice_mode:
                user_text = console.input(
                    "[bold magenta]Voice Mode[/bold magenta] ([Enter]=speak, or type /command): "
                ).strip()
            else:
                user_text = console.input("[bold green]You[/bold green] > ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\n[cyan]JARVIS signing off.[/cyan]")
            break

        content_msg: types.Content | None = None

        if voice_mode and not user_text:
            wav_bytes = voice.record_push_to_talk()
            if not wav_bytes:
                console.print("[red]No audio captured or microphone unavailable.[/red]")
                continue
            content_msg = types.Content(
                role="user",
                parts=[
                    types.Part.from_text(
                        text="Listen to my voice request and respond concisely as JARVIS."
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
                console.print("[cyan]JARVIS signing off, sir.[/cyan]")
                break
            if cmd == "/help":
                _print_help()
                continue
            if cmd == "/memory":
                _print_memories()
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
                wav_bytes = voice.record_push_to_talk()
                if not wav_bytes:
                    console.print("[red]No audio captured.[/red]")
                    continue
                content_msg = types.Content(
                    role="user",
                    parts=[
                        types.Part.from_text(
                            text="Listen to my voice request and respond concisely as JARVIS."
                        ),
                        types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                    ],
                )
            elif cmd == "/clear":
                session_id = str(uuid.uuid4())
                console.print("[cyan]Started a fresh session.[/cyan]")
                continue
            elif cmd == "/model":
                if not arg:
                    console.print(f"Current model: [green]{current_model}[/green]")
                    continue
                current_model = arg
                runner = Runner(
                    app_name=APP_NAME,
                    agent=build_jarvis_agent(current_model),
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
                console.print("[cyan]JARVIS signing off, sir.[/cyan]")
                break
            content_msg = types.Content(
                role="user",
                parts=[types.Part.from_text(text=user_text)],
            )

        if content_msg is None:
            continue

        try:
            with console.status("[cyan]JARVIS is thinking...[/cyan]", spinner="dots"):
                reply = await _run_turn(runner, session_id, content_msg)
        except Exception as exc:
            console.print(f"[bold red]Error:[/bold red] {exc}")
            continue

        if not reply:
            reply = "(No text response returned.)"

        console.print(
            Panel(Markdown(reply), title="JARVIS", border_style="cyan")
        )
        if speak_replies:
            voice.speak(reply)


def main() -> None:
    """Synchronous CLI entrypoint."""
    asyncio.run(run_cli())
