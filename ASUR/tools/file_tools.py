"""Workspace-scoped file management tools for JARVIS."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ASUR.config import get_config


def _resolve_workspace_path(raw_path: str) -> tuple[Path | None, str | None]:
    """Resolve a path and ensure it stays inside the configured workspace root."""
    root = get_config().workspace_root
    candidate = Path(raw_path).expanduser()
    resolved = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
    try:
        resolved.relative_to(root)
    except ValueError:
        return None, (
            f"Access denied: '{resolved}' is outside workspace root '{root}'. "
            "Set JARVIS_WORKSPACE in .env to change the allowed directory."
        )
    return resolved, None


def list_directory(path: str = ".") -> dict[str, Any]:
    """List files and folders within the workspace directory.

    Args:
        path: Relative or absolute path inside the configured workspace.
    """
    resolved, err = _resolve_workspace_path(path)
    if err or resolved is None:
        return {"status": "error", "message": err}
    if not resolved.exists():
        return {"status": "error", "message": f"Directory not found: {resolved}"}
    if not resolved.is_dir():
        return {"status": "error", "message": f"Not a directory: {resolved}"}

    entries: list[dict[str, Any]] = []
    for item in sorted(resolved.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if item.name in {".git", ".venv", "__pycache__"}:
            continue
        entries.append(
            {
                "name": item.name,
                "type": "dir" if item.is_dir() else "file",
                "size_bytes": item.stat().st_size if item.is_file() else None,
            }
        )
    return {
        "status": "ok",
        "path": str(resolved),
        "count": len(entries),
        "entries": entries[:200],
    }


def read_text_file(
    path: str,
    start_line: int = 1,
    max_lines: int = 200,
) -> dict[str, Any]:
    """Read lines from a UTF-8 text file inside the workspace.

    Args:
        path: File path inside the workspace.
        start_line: 1-based starting line number.
        max_lines: Maximum number of lines to return (capped at 400).
    """
    resolved, err = _resolve_workspace_path(path)
    if err or resolved is None:
        return {"status": "error", "message": err}
    if not resolved.is_file():
        return {"status": "error", "message": f"File not found: {resolved}"}

    safe_start = max(1, start_line)
    safe_limit = max(1, min(max_lines, 400))
    try:
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return {"status": "error", "message": str(exc)}

    end_idx = min(len(lines), safe_start - 1 + safe_limit)
    excerpt = lines[safe_start - 1 : end_idx]
    return {
        "status": "ok",
        "path": str(resolved),
        "total_lines": len(lines),
        "start_line": safe_start,
        "end_line": safe_start + len(excerpt) - 1 if excerpt else safe_start - 1,
        "content": "\n".join(excerpt),
    }


def write_text_file(path: str, content: str, append: bool = False) -> dict[str, Any]:
    """Create, overwrite, or append to a text file inside the workspace.

    Args:
        path: Target file path inside the workspace.
        content: Text content to write.
        append: If True, append to the end of the file instead of overwriting.
    """
    resolved, err = _resolve_workspace_path(path)
    if err or resolved is None:
        return {"status": "error", "message": err}

    try:
        resolved.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if append else "w"
        with resolved.open(mode, encoding="utf-8") as handle:
            handle.write(content)
    except OSError as exc:
        return {"status": "error", "message": str(exc)}

    return {
        "status": "ok",
        "path": str(resolved),
        "mode": "appended" if append else "written",
        "bytes_written": len(content.encode("utf-8")),
    }


def search_files(pattern: str, directory: str = ".") -> dict[str, Any]:
    """Search for files by filename glob or text content inside the workspace.

    Args:
        pattern: Glob pattern (e.g. '*.py') or substring to match in filenames/contents.
        directory: Subdirectory inside the workspace to search.
    """
    resolved, err = _resolve_workspace_path(directory)
    if err or resolved is None:
        return {"status": "error", "message": err}
    if not resolved.is_dir():
        return {"status": "error", "message": f"Directory not found: {resolved}"}

    query = pattern.strip()
    if not query:
        return {"status": "error", "message": "Search pattern cannot be empty."}

    filename_matches: list[str] = []
    content_matches: list[dict[str, Any]] = []
    ignored = {".git", ".venv", "__pycache__", "node_modules"}

    for item in resolved.rglob("*"):
        if any(part in ignored for part in item.parts):
            continue
        if not item.is_file():
            continue
        rel = str(item.relative_to(resolved))
        if item.match(query) or query.lower() in item.name.lower():
            filename_matches.append(rel)
        if item.stat().st_size <= 250_000:
            try:
                text = item.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for idx, line in enumerate(text.splitlines(), start=1):
                if query.lower() in line.lower():
                    content_matches.append(
                        {"file": rel, "line": idx, "snippet": line.strip()[:160]}
                    )
                    if len(content_matches) >= 40:
                        break
        if len(filename_matches) >= 50 and len(content_matches) >= 40:
            break

    return {
        "status": "ok",
        "directory": str(resolved),
        "filename_matches": filename_matches[:50],
        "content_matches": content_matches[:40],
    }
