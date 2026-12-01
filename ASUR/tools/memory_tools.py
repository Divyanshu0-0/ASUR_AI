"""Persistent long-term memory tools for JARVIS."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ASUR.config import get_config

VALID_CATEGORIES = {"fact", "preference", "task", "contact", "note"}


def _memory_path() -> Path:
    return get_config().memory_file


def _load_store(path: Path | None = None) -> dict[str, dict[str, Any]]:
    target = path or _memory_path()
    if not target.exists():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {str(k): v for k, v in data.items() if isinstance(v, dict)}


def _save_store(store: dict[str, dict[str, Any]], path: Path | None = None) -> None:
    target = path or _memory_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=".memory_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(store, handle, indent=2, ensure_ascii=False)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def remember_fact(key: str, value: str, category: str = "fact") -> dict[str, Any]:
    """Save or update a persistent memory about the user, preferences, or tasks.

    Args:
        key: Short identifier for the memory (e.g., 'user_name', 'preferred_editor').
        value: The information to store.
        category: One of 'fact', 'preference', 'task', 'contact', or 'note'.
    """
    clean_key = key.strip().lower().replace(" ", "_")
    if not clean_key:
        return {"status": "error", "message": "Memory key cannot be empty."}
    clean_value = value.strip()
    if not clean_value:
        return {"status": "error", "message": "Memory value cannot be empty."}

    norm_cat = category.strip().lower()
    if norm_cat not in VALID_CATEGORIES:
        norm_cat = "note"

    store = _load_store()
    now = datetime.now(timezone.utc).isoformat()
    existing = store.get(clean_key, {})
    store[clean_key] = {
        "key": clean_key,
        "value": clean_value,
        "category": norm_cat,
        "created_at": existing.get("created_at", now),
        "updated_at": now,
    }
    _save_store(store)
    return {
        "status": "saved",
        "key": clean_key,
        "value": clean_value,
        "category": norm_cat,
    }


def recall_memories(query: str = "", category: str = "") -> dict[str, Any]:
    """Search or list stored long-term memories.

    Args:
        query: Optional keyword to filter memories by key or value.
        category: Optional category filter ('fact', 'preference', 'task', 'contact', 'note').
    """
    store = _load_store()
    norm_query = query.strip().lower()
    norm_cat = category.strip().lower()

    matches: list[dict[str, Any]] = []
    for entry in store.values():
        if norm_cat and entry.get("category", "").lower() != norm_cat:
            continue
        if norm_query:
            haystack = f"{entry.get('key', '')} {entry.get('value', '')}".lower()
            if norm_query not in haystack:
                continue
        matches.append(entry)

    matches.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
    return {"status": "ok", "count": len(matches), "memories": matches}


def forget_memory(key: str) -> dict[str, Any]:
    """Delete a saved memory by its key.

    Args:
        key: Identifier of the memory to remove.
    """
    clean_key = key.strip().lower().replace(" ", "_")
    store = _load_store()
    if clean_key not in store:
        return {"status": "not_found", "key": clean_key}
    removed = store.pop(clean_key)
    _save_store(store)
    return {"status": "deleted", "key": clean_key, "removed_value": removed.get("value")}


def format_memories_for_prompt(limit: int = 25) -> str:
    """Return a concise summary of stored memories for system instructions."""
    result = recall_memories()
    memories = result["memories"][:limit]
    if not memories:
        return "No saved user memories yet."
    lines = [
        f"- [{m.get('category', 'fact')}] {m.get('key')}: {m.get('value')}"
        for m in memories
    ]
    return "\n".join(lines)
