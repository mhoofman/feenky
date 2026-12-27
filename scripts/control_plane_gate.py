#!/usr/bin/env python3
"""Shared immutable control-plane path protection using Python stdlib only."""

from __future__ import annotations

import posixpath

__all__ = [
    "CONTROL_PLANE_FILENAMES",
    "CONTROL_PLANE_PREFIXES",
    "is_control_plane_path",
    "is_traversal_path",
    "normalize_path",
]

CONTROL_PLANE_PREFIXES = (
    ".github/",
    ".gemini/",
    ".claude/",
    ".cursor/",
    ".codex/",
)

CONTROL_PLANE_FILENAMES = {
    "agents.md",
    "claude.md",
    "gemini.md",
    "copilot.md",
}


def normalize_path(path: str) -> str:
    cleaned = str(path or "").strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned:
        return ""
    norm = posixpath.normpath(cleaned)
    return "" if norm == "." else norm


def is_traversal_path(path: str) -> bool:
    parts = path.split("/")
    return path.startswith("/") or ".." in parts


def is_control_plane_path(path: str) -> bool:
    lower = path.lower()
    if any(lower.startswith(prefix) for prefix in CONTROL_PLANE_PREFIXES):
        return True
    basename = posixpath.basename(lower)
    return basename in CONTROL_PLANE_FILENAMES
