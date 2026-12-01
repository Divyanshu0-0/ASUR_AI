"""Safe shell command runner with blocklist and user confirmation hook."""

from __future__ import annotations

import re
import subprocess
import sys
from typing import Any, Callable

from ASUR.config import get_config

ConfirmHandler = Callable[[str], bool]
_confirm_handler: ConfirmHandler | None = None

DANGEROUS_PATTERNS = [
    r"\brm\s+-rf\b",
    r"\bdel\s+/[sqf]",
    r"\brd\s+/s\b",
    r"\brmdir\s+/s\b",
    r"\bformat\b\s+[a-z]:",
    r"\bdiskpart\b",
    r"\bshutdown\b",
    r"\brestart-computer\b",
    r"\bstop-computer\b",
    r"\bremove-item\b.*-recurse",
    r"\breg\s+delete\b",
    r"\bmkfs\b",
    r"\bdd\s+if=",
]


def set_shell_confirm_handler(handler: ConfirmHandler | None) -> None:
    """Register an interactive confirmation callback for shell execution."""
    global _confirm_handler
    _confirm_handler = handler


def is_command_blocked(command: str) -> str | None:
    """Return a reason string if the command matches a destructive pattern."""
    lowered = command.strip().lower()
    if not lowered:
        return "Command cannot be empty."
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, lowered):
            return f"Blocked potentially destructive command matching '{pattern}'."
    return None


def run_shell_command(command: str, timeout_seconds: int = 20) -> dict[str, Any]:
    """Run a terminal command inside the workspace after safety checks and confirmation.

    Args:
        command: Shell command to execute inside the workspace directory.
        timeout_seconds: Maximum execution time in seconds (1 to 60).
    """
    blocked_reason = is_command_blocked(command)
    if blocked_reason:
        return {"status": "blocked", "message": blocked_reason}

    cfg = get_config()
    if not cfg.auto_approve_shell:
        if _confirm_handler is not None:
            approved = _confirm_handler(command)
            if not approved:
                return {
                    "status": "cancelled",
                    "message": "User declined to run the command.",
                    "command": command,
                }
        elif not cfg.allow_headless_shell:
            return {
                "status": "confirmation_required",
                "message": (
                    "Shell execution requires interactive CLI confirmation or "
                    "JARVIS_ALLOW_HEADLESS_SHELL=true."
                ),
                "command": command,
            }

    safe_timeout = max(1, min(timeout_seconds, 60))
    try:
        if sys.platform.startswith("win"):
            args = ["powershell", "-NoProfile", "-Command", command]
            proc = subprocess.run(
                args,
                cwd=cfg.workspace_root,
                capture_output=True,
                text=True,
                timeout=safe_timeout,
            )
        else:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=cfg.workspace_root,
                capture_output=True,
                text=True,
                timeout=safe_timeout,
            )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "message": f"Command timed out after {safe_timeout} seconds.",
            "command": command,
        }
    except OSError as exc:
        return {"status": "error", "message": str(exc)}

    return {
        "status": "ok" if proc.returncode == 0 else "failed",
        "exit_code": proc.returncode,
        "stdout": proc.stdout[-4000:],
        "stderr": proc.stderr[-2000:],
    }
