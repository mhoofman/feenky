#!/usr/bin/env python3
"""Parse @feenky ChatOps commands from GitHub issue and PR comments.

Uses Python 3 standard library only and always exits 0 after evaluation with
structured JSON output so workflows can route commands or usage errors cleanly.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
from pathlib import Path
from typing import Any

__all__ = [
    "SUPPORTED_COMMANDS",
    "main",
    "parse_comment",
    "write_github_output",
]

SUPPORTED_COMMANDS = ("plan", "implement", "fix-ci", "review")
_ISSUE_ONLY_COMMANDS = frozenset({"plan", "implement"})
_PR_ONLY_COMMANDS = frozenset({"fix-ci", "review"})
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_MAX_ARGS_LEN = 1000


def _parse_bool(raw: str | bool | None) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in {"1", "true", "yes", "on"}


def parse_comment(
    body: str | None,
    *,
    is_pull_request: bool = False,
    trigger: str = "@feenky",
) -> dict[str, Any]:
    trigger_clean = str(trigger or "@feenky").strip()
    trigger_lower = trigger_clean.lower()
    text = str(body or "")

    in_fence = False
    fence_char = ""
    fence_len = 0
    matched_remainder: str | None = None

    for raw_line in text.splitlines():
        fence_match = _FENCE_RE.match(raw_line)
        if fence_match:
            marker = fence_match.group(1)
            if not in_fence:
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
            elif marker[0] == fence_char and len(marker) >= fence_len:
                in_fence = False
                fence_char = ""
                fence_len = 0
            continue

        if in_fence:
            continue

        stripped = raw_line.strip()
        if not stripped or stripped.startswith(">"):
            continue

        lower = stripped.lower()
        if lower == trigger_lower:
            matched_remainder = ""
            break
        if lower.startswith(trigger_lower) and stripped[len(trigger_clean)].isspace():
            matched_remainder = stripped[len(trigger_clean) :].strip()
            break

    if matched_remainder is None:
        return {
            "matched": False,
            "valid": False,
            "command": "",
            "args": "",
            "reason": f"No {trigger_clean} command found",
        }

    if not matched_remainder:
        return {
            "matched": True,
            "valid": False,
            "command": "",
            "args": "",
            "reason": (
                "Unsupported command '<empty>'. "
                f"Supported commands: {', '.join(SUPPORTED_COMMANDS)}."
            ),
        }

    parts = matched_remainder.split(None, 1)
    command = parts[0].strip().lower()
    args = parts[1].strip()[:_MAX_ARGS_LEN] if len(parts) > 1 else ""

    if command not in SUPPORTED_COMMANDS:
        return {
            "matched": True,
            "valid": False,
            "command": command,
            "args": args,
            "reason": (
                f"Unsupported command '{command}'. "
                f"Supported commands: {', '.join(SUPPORTED_COMMANDS)}."
            ),
        }

    if command in _ISSUE_ONLY_COMMANDS and is_pull_request:
        return {
            "matched": True,
            "valid": False,
            "command": command,
            "args": args,
            "reason": f"{trigger_clean} {command} can only be run on issues, not pull requests.",
        }

    if command in _PR_ONLY_COMMANDS and not is_pull_request:
        return {
            "matched": True,
            "valid": False,
            "command": command,
            "args": args,
            "reason": f"{trigger_clean} {command} can only be run on pull requests.",
        }

    return {
        "matched": True,
        "valid": True,
        "command": command,
        "args": args,
        "reason": "",
    }


def write_github_output(path: str | Path, result: dict[str, Any]) -> None:
    delim = f"CHATOPS_PARSER_{os.getpid()}_{random.randint(0, 999999)}"
    matched = "true" if result.get("matched") else "false"
    valid = "true" if result.get("valid") else "false"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"matched={matched}\n")
        fh.write(f"valid={valid}\n")
        fh.write(f"command={result.get('command', '')}\n")
        fh.write(f"args<<{delim}\n")
        fh.write(f"{result.get('args', '')}\n")
        fh.write(f"{delim}\n")
        fh.write(f"reason<<{delim}\n")
        fh.write(f"{result.get('reason', '')}\n")
        fh.write(f"{delim}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Parse @feenky ChatOps commands from a GitHub comment body."
    )
    parser.add_argument("--body", default="", help="Inline comment body text")
    parser.add_argument("--body-file", help="Path to file containing comment body text")
    parser.add_argument(
        "--is-pull-request",
        default="false",
        help="Whether the comment was posted on a pull request ('true' or 'false')",
    )
    parser.add_argument(
        "--trigger",
        default="@feenky",
        help="ChatOps trigger prefix (default: @feenky)",
    )
    parser.add_argument("--output-json", help="Write parser result JSON to PATH")
    parser.add_argument("--github-output", help="Append step outputs to PATH")
    args = parser.parse_args(argv)

    if args.body_file:
        body = Path(args.body_file).read_text(encoding="utf-8", errors="replace")
    else:
        body = args.body

    result = parse_comment(
        body,
        is_pull_request=_parse_bool(args.is_pull_request),
        trigger=args.trigger,
    )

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
