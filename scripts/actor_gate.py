#!/usr/bin/env python3
"""Shared actor and label-event authorization gate using Python stdlib only.

Prevents unauthorized external users and bots from triggering ChatOps commands
or write-capable workflows on public and private repositories. Always exits 0
after evaluation with structured JSON output so workflows can skip or escalate
cleanly.
"""

from __future__ import annotations

import argparse
import json
import os
import random
from pathlib import Path
from typing import Any

__all__ = [
    "DEFAULT_ALLOWED_ASSOCIATIONS",
    "evaluate_actor",
    "evaluate_label_event",
    "main",
    "normalize_login",
    "write_github_output",
]

DEFAULT_ALLOWED_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})


def normalize_login(login: str | None) -> str:
    value = str(login or "").strip().removeprefix("@")
    return value.strip().lower()


def _split_csv_values(values: list[str] | set[str] | tuple[str, ...] | None) -> list[str]:
    result: list[str] = []
    if not values:
        return result
    for raw in values:
        for part in str(raw).split(","):
            cleaned = part.strip()
            if cleaned:
                result.append(cleaned)
    return result


def evaluate_actor(
    actor: str | None,
    *,
    allowed_actors: list[str] | set[str] | tuple[str, ...] | None = None,
    repo_owner: str | None = None,
    actor_type: str | None = None,
    allow_bots: bool = False,
    author_association: str | None = None,
    allowed_associations: list[str] | set[str] | tuple[str, ...] | None = None,
    repo_visibility: str | None = None,
) -> dict[str, Any]:
    reasons: list[str] = []
    actor_norm = normalize_login(actor)
    if not actor_norm:
        reasons.append("Missing or empty triggering actor")

    allowlist = {normalize_login(item) for item in _split_csv_values(allowed_actors)}
    allowlist.discard("")
    if not allowlist and repo_owner:
        owner_norm = normalize_login(repo_owner)
        if owner_norm:
            allowlist.add(owner_norm)

    if not allowlist:
        reasons.append("No allowed actors configured (fail-closed)")

    is_bot = actor_norm.endswith("[bot]") or str(actor_type or "").strip().lower() == "bot"
    if actor_norm and is_bot and not allow_bots:
        reasons.append(f"Bot actor '{actor_norm}' is not permitted")

    if actor_norm and allowlist and actor_norm not in allowlist:
        reasons.append(f"Actor '{actor_norm}' is not in allowed actors")

    assoc_raw = str(author_association or "").strip().upper()
    if assoc_raw:
        assoc_allowlist = {
            item.upper() for item in _split_csv_values(allowed_associations)
        } or set(DEFAULT_ALLOWED_ASSOCIATIONS)
        if assoc_raw not in assoc_allowlist:
            reasons.append(f"Author association '{assoc_raw}' is not permitted")

    result: dict[str, Any] = {
        "allowed": not reasons,
        "mode": "actor",
        "actor": actor_norm,
        "reasons": list(dict.fromkeys(reasons)),
    }
    if repo_visibility is not None:
        result["repo_visibility"] = str(repo_visibility).strip().lower()
    return result


def evaluate_label_event(
    events: list[dict[str, Any]] | None,
    *,
    required_label: str | None,
    allowed_actors: list[str] | set[str] | tuple[str, ...] | None = None,
    repo_owner: str | None = None,
    allow_bots: bool = False,
    repo_visibility: str | None = None,
) -> dict[str, Any]:
    label_norm = str(required_label or "").strip().lower()
    if not label_norm:
        result: dict[str, Any] = {
            "allowed": False,
            "mode": "label-event",
            "label": "",
            "actor": "",
            "reasons": ["Missing required label name"],
        }
        if repo_visibility is not None:
            result["repo_visibility"] = str(repo_visibility).strip().lower()
        return result

    latest_event: dict[str, Any] | None = None
    for event in events or []:
        if not isinstance(event, dict):
            continue
        event_name = str(event.get("event") or "").strip().lower()
        if event_name not in {"labeled", "unlabeled"}:
            continue
        label_obj = event.get("label") or {}
        event_label = str(label_obj.get("name") or "").strip().lower()
        if event_label == label_norm:
            latest_event = event

    if latest_event is None:
        result = {
            "allowed": False,
            "mode": "label-event",
            "label": label_norm,
            "actor": "",
            "reasons": [f"No 'labeled' event found for label '{label_norm}'"],
        }
        if repo_visibility is not None:
            result["repo_visibility"] = str(repo_visibility).strip().lower()
        return result

    latest_name = str(latest_event.get("event") or "").strip().lower()
    actor_obj = latest_event.get("actor") or {}
    actor_login = str(actor_obj.get("login") or "")
    actor_type = str(actor_obj.get("type") or "")

    if latest_name == "unlabeled":
        result = {
            "allowed": False,
            "mode": "label-event",
            "label": label_norm,
            "actor": normalize_login(actor_login),
            "reasons": [f"Label '{label_norm}' was subsequently removed"],
        }
        if repo_visibility is not None:
            result["repo_visibility"] = str(repo_visibility).strip().lower()
        return result

    actor_result = evaluate_actor(
        actor_login,
        allowed_actors=allowed_actors,
        repo_owner=repo_owner,
        actor_type=actor_type,
        allow_bots=allow_bots,
        repo_visibility=repo_visibility,
    )
    actor_result["mode"] = "label-event"
    actor_result["label"] = label_norm
    return actor_result


def write_github_output(path: str | Path, result: dict[str, Any]) -> None:
    delim = f"ACTOR_GATE_{os.getpid()}_{random.randint(0, 999999)}"
    allowed = "true" if result.get("allowed") else "false"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"allowed={allowed}\n")
        fh.write(f"actor={result.get('actor', '')}\n")
        fh.write(f"reasons<<{delim}\n")
        fh.writelines(f"{reason}\n" for reason in result.get("reasons") or [])
        fh.write(f"{delim}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Authorize triggering actors and label events for Feenky workflows."
    )
    parser.add_argument("--actor", help="Triggering GitHub login (actor mode)")
    parser.add_argument("--actor-type", help="GitHub actor type (e.g. User, Bot)")
    parser.add_argument(
        "--allowed-actor",
        action="append",
        help="Allowed GitHub login (repeatable or comma-separated)",
    )
    parser.add_argument(
        "--repo-owner",
        help="Repository owner login used as default allowlist when --allowed-actor is omitted",
    )
    parser.add_argument(
        "--allow-bots",
        action="store_true",
        help="Allow bot actors (still must appear in allowed actors)",
    )
    parser.add_argument(
        "--author-association",
        help="GitHub author_association (e.g. OWNER, COLLABORATOR, NONE)",
    )
    parser.add_argument(
        "--allowed-association",
        action="append",
        help="Allowed author_association values (repeatable or comma-separated)",
    )
    parser.add_argument(
        "--repo-visibility",
        help="Optional repository visibility metadata (e.g. public, private)",
    )
    parser.add_argument(
        "--events-json",
        help="Path to GitHub issue timeline/events JSON (enables label-event mode)",
    )
    parser.add_argument(
        "--required-label",
        help="Required label name when using --events-json",
    )
    parser.add_argument("--output-json", help="Write gate result JSON to PATH")
    parser.add_argument("--github-output", help="Append step outputs to PATH")
    args = parser.parse_args(argv)

    if args.events_json:
        events = json.loads(Path(args.events_json).read_text(encoding="utf-8"))
        result = evaluate_label_event(
            events,
            required_label=args.required_label,
            allowed_actors=args.allowed_actor,
            repo_owner=args.repo_owner,
            allow_bots=args.allow_bots,
            repo_visibility=args.repo_visibility,
        )
    else:
        result = evaluate_actor(
            args.actor,
            allowed_actors=args.allowed_actor,
            repo_owner=args.repo_owner,
            actor_type=args.actor_type,
            allow_bots=args.allow_bots,
            author_association=args.author_association,
            allowed_associations=args.allowed_association,
            repo_visibility=args.repo_visibility,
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
