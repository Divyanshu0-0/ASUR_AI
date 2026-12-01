"""System diagnostics, application launcher, and clipboard tools for JARVIS."""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
import webbrowser
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import psutil

WINDOWS_APP_ALIASES: dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "explorer": ["explorer.exe"],
    "terminal": ["wt.exe"],
    "wt": ["wt.exe"],
    "powershell": ["powershell.exe"],
    "cmd": ["cmd.exe"],
    "vscode": ["code"],
    "code": ["code"],
    "chrome": [
        "chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ],
    "edge": [
        "msedge",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ],
    "firefox": [
        "firefox",
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
    ],
    "taskmgr": ["taskmgr.exe"],
    "task_manager": ["taskmgr.exe"],
    "settings": ["ms-settings:"],
}


def get_current_datetime() -> dict[str, Any]:
    """Return the local date, time, weekday, and timezone."""
    now = datetime.now().astimezone()
    return {
        "status": "ok",
        "date": now.strftime("%Y-%m-%d"),
        "time": now.strftime("%H:%M:%S"),
        "time_12h": now.strftime("%I:%M %p"),
        "weekday": now.strftime("%A"),
        "timezone": str(now.tzinfo),
        "iso": now.isoformat(),
    }


def get_system_status() -> dict[str, Any]:
    """Return live CPU, memory, disk, battery, and OS metrics for this PC."""
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.abspath(os.sep))
    battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    boot_dt = datetime.fromtimestamp(psutil.boot_time()).astimezone()

    info: dict[str, Any] = {
        "status": "ok",
        "os": f"{platform.system()} {platform.release()}",
        "machine": platform.machine(),
        "python": platform.python_version(),
        "cpu_percent": psutil.cpu_percent(interval=0.2),
        "cpu_cores_logical": psutil.cpu_count(logical=True),
        "memory_percent": vm.percent,
        "memory_used_gb": round(vm.used / (1024**3), 2),
        "memory_total_gb": round(vm.total / (1024**3), 2),
        "disk_percent": disk.percent,
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "disk_total_gb": round(disk.total / (1024**3), 2),
        "boot_time": boot_dt.strftime("%Y-%m-%d %H:%M"),
    }
    if battery is not None:
        info["battery_percent"] = round(battery.percent, 1)
        info["power_plugged"] = battery.power_plugged
    return info


def open_url(url: str) -> dict[str, Any]:
    """Open an HTTP or HTTPS URL in the default web browser.

    Args:
        url: Full web URL starting with http:// or https://.
    """
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return {
            "status": "error",
            "message": "Only valid http:// or https:// URLs can be opened.",
        }
    opened = webbrowser.open(url.strip())
    return {
        "status": "ok" if opened else "warning",
        "url": url.strip(),
        "opened": bool(opened),
    }


def launch_application(app_name: str) -> dict[str, Any]:
    """Launch an approved desktop application by common name.

    Args:
        app_name: App alias such as 'notepad', 'calculator', 'explorer', 'chrome',
            'edge', 'firefox', 'vscode', 'terminal', 'paint', or 'settings'.
    """
    key = app_name.strip().lower().replace(" ", "_")
    if sys.platform.startswith("win"):
        candidates = WINDOWS_APP_ALIASES.get(key)
        if not candidates:
            return {
                "status": "error",
                "message": (
                    f"Application '{app_name}' is not in the safe launcher allowlist. "
                    f"Allowed apps: {', '.join(sorted(WINDOWS_APP_ALIASES))}."
                ),
            }
        for candidate in candidates:
            if candidate.startswith("ms-"):
                os.startfile(candidate)  # type: ignore[attr-defined]
                return {"status": "ok", "launched": key, "target": candidate}
            resolved = shutil.which(candidate) or (
                candidate if os.path.exists(candidate) else None
            )
            if resolved:
                subprocess.Popen(
                    [resolved],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return {"status": "ok", "launched": key, "target": resolved}
        return {
            "status": "error",
            "message": f"Could not find executable for '{app_name}' on this system.",
        }

    # Non-Windows fallback for allowlisted binary names
    safe_unix = {"code", "firefox", "chrome", "chromium", "terminal"}
    if key not in safe_unix:
        return {
            "status": "error",
            "message": f"Unsupported app '{app_name}' on {platform.system()}.",
        }
    resolved = shutil.which(key)
    if not resolved:
        return {"status": "error", "message": f"Executable '{key}' not found in PATH."}
    subprocess.Popen([resolved], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"status": "ok", "launched": key, "target": resolved}


def get_clipboard() -> dict[str, Any]:
    """Read the current plain-text contents of the system clipboard."""
    try:
        if sys.platform.startswith("win"):
            import win32clipboard  # type: ignore[import-untyped]

            win32clipboard.OpenClipboard()
            try:
                data = win32clipboard.GetClipboardData()
            finally:
                win32clipboard.CloseClipboard()
            return {"status": "ok", "text": str(data)[:4000]}
    except Exception as exc:
        return {"status": "error", "message": f"Could not read clipboard: {exc}"}

    return {"status": "error", "message": "Clipboard access is only configured for Windows."}


def set_clipboard(text: str) -> dict[str, Any]:
    """Copy text onto the system clipboard.

    Args:
        text: Text to place on the clipboard.
    """
    try:
        if sys.platform.startswith("win"):
            import win32clipboard  # type: ignore[import-untyped]

            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()
            return {"status": "ok", "chars_copied": len(text)}
    except Exception as exc:
        return {"status": "error", "message": f"Could not write clipboard: {exc}"}

    return {"status": "error", "message": "Clipboard access is only configured for Windows."}
