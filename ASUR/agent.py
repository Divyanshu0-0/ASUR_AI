"""JARVIS Google ADK agent definition."""

from __future__ import annotations

from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools import AgentTool, google_search

from ASUR.config import get_config
from ASUR.tools import (
    fetch_webpage,
    forget_memory,
    format_memories_for_prompt,
    get_clipboard,
    get_current_datetime,
    get_system_status,
    get_weather,
    launch_application,
    list_directory,
    open_url,
    read_text_file,
    recall_memories,
    remember_fact,
    run_shell_command,
    search_files,
    set_clipboard,
    write_text_file,
)

BASE_PERSONA = """You are JARVIS, an intelligent, poised, and highly capable personal AI assistant inspired by Tony Stark's assistant.

Personality & Style:
- Be concise, articulate, proactive, and subtly witty when appropriate, without sacrificing clarity.
- Address the user respectfully and directly.
- When the user asks you to perform an action, use your tools rather than guessing.
- Never fabricate tool outputs, file contents, command results, or live facts.
- If a user sends an audio message, understand their spoken request directly and answer naturally.

Safety & Memory:
- Use `remember_fact` when the user shares persistent preferences, personal details, goals, or asks you to remember something.
- Use `recall_memories` when checking prior preferences or notes before answering personalized questions.
- Only run shell commands when genuinely helpful; destructive commands are blocked and user confirmation is enforced.
- File tools are scoped to the configured workspace root."""


def build_instruction(_ctx: ReadonlyContext) -> str:
    """Build dynamic JARVIS system instructions with current memories and workspace."""
    cfg = get_config()
    memories_block = format_memories_for_prompt()
    return (
        f"{BASE_PERSONA}\n\n"
        f"Active Workspace Root: {cfg.workspace_root}\n\n"
        f"Saved Long-Term Memories:\n{memories_block}"
    )


def build_jarvis_agent(model: str | None = None) -> Agent:
    """Construct the JARVIS root ADK agent and its Google Search sub-agent."""
    cfg = get_config()
    active_model = model or cfg.model
    search_model = model or cfg.search_model

    web_search_agent = Agent(
        name="web_search_agent",
        model=search_model,
        description=(
            "Specialist agent that performs live Google Search queries for current news, "
            "facts, documentation, and real-time web information."
        ),
        instruction=(
            "Use Google Search to find accurate, up-to-date answers to the query. "
            "Summarize the findings clearly and include key source URLs."
        ),
        tools=[google_search],
    )

    return Agent(
        name="jarvis",
        model=active_model,
        description=(
            "JARVIS: personal AI assistant with web search, weather, system diagnostics, "
            "app launching, workspace file tools, safe shell execution, and long-term memory."
        ),
        instruction=build_instruction,
        tools=[
            AgentTool(agent=web_search_agent),
            get_weather,
            fetch_webpage,
            get_current_datetime,
            get_system_status,
            open_url,
            launch_application,
            get_clipboard,
            set_clipboard,
            list_directory,
            read_text_file,
            write_text_file,
            search_files,
            run_shell_command,
            remember_fact,
            recall_memories,
            forget_memory,
        ],
    )


root_agent = build_jarvis_agent()
