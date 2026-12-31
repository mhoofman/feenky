#!/usr/bin/env python3
"""Shared immutable control-plane path protection using Python stdlib only."""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import random
from pathlib import Path
from typing import Any

__all__ = [
    "CONTROL_PLANE_FILENAMES",
    "CONTROL_PLANE_PREFIXES",
    "evaluate",
    "is_control_plane_path",
    "is_traversal_path",
    "main",
    "normalize_path",
    "write_github_output",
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


def evaluate(
    changed_files: list[str],
    *,
    allow_empty: bool = False,
) -> dict[str, Any]:
    files = list(
        dict.fromkeys(norm for f in (changed_files or []) if (norm := normalize_path(f)))
    )
    violations: list[str] = []
    reasons: list[str] = []

    if not files and not allow_empty:
        reasons.append("No changed files detected")

    for path in files:
        if is_traversal_path(path):
            violations.append(path)
            reasons.append(f"Disallowed path traversal or absolute path: {path}")
        elif is_control_plane_path(path):
            violations.append(path)
            reasons.append(f"Protected control-plane path modified: {path}")

    return {
        "passed": not reasons,
        "checked_files": files,
        "violations": violations,
        "reasons": list(dict.fromkeys(reasons)),
    }


def write_github_output(path: str | Path, result: dict[str, Any]) -> None:
    delim = f"CONTROL_PLANE_GATE_{os.getpid()}_{random.randint(0, 999999)}"
    passed = "true" if result.get("passed") else "false"
    violations = result.get("violations") or []
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"passed={passed}\n")
        fh.write(f"violation_count={len(violations)}\n")
        fh.write(f"reasons<<{delim}\n")
        fh.writelines(f"{reason}\n" for reason in result.get("reasons") or [])
        fh.write(f"{delim}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Block modifications to protected control-plane paths."
    )
    parser.add_argument(
        "--changed-files-file",
        help="Path to newline-separated changed files list",
    )
    parser.add_argument(
        "--file",
        dest="files",
        action="append",
        default=[],
        help="Changed file path to check (repeatable)",
    )
    parser.add_argument(
        "--allow-empty",
        action="store_true",
        help="Treat an empty changed-files list as passing",
    )
    parser.add_argument("--output-json", help="Write gate result JSON to PATH")
    parser.add_argument("--github-output", help="Append step outputs to PATH")
    args = parser.parse_args(argv)

    changed: list[str] = []
    if args.changed_files_file and Path(args.changed_files_file).exists():
        changed.extend(Path(args.changed_files_file).read_text(encoding="utf-8").splitlines())
    changed.extend(args.files or [])

    result = evaluate(changed, allow_empty=args.allow_empty)

    rendered = json.dumps(result, indent=2) + "\n"
    if args.output_json:
        Path(args.output_json).write_text(rendered, encoding="utf-8")
    if args.github_output:
        write_github_output(args.github_output, result)
    if not args.output_json:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
