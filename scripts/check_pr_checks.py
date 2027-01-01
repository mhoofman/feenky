#!/usr/bin/env python3
"""Evaluate aggregate GitHub Check Runs and Commit Statuses for a commit SHA."""

from __future__ import annotations

import argparse
import json
import os
import random
from pathlib import Path
from typing import Any

DEFAULT_EXCLUDE_NAMES = {
    "dependabot agent",
    "agent",
    "dependabot-agent",
    "feenky pr review",
    "feenky pr review / feenky pr review",
    "pr review agent",
    "feenky ci autofix",
    "feenky ci autofix / feenky ci autofix",
    "ci autofix agent",
}
DEFAULT_EXCLUDE_SUFFIXES = (" / feenky pr review", " / feenky ci autofix")
PASSING_CONCLUSIONS = {"success", "skipped", "neutral"}


def _is_excluded_name(name: str, excluded: set[str]) -> bool:
    lower = name.lower()
    if lower in excluded:
        return True
    return any(lower.endswith(suffix) for suffix in DEFAULT_EXCLUDE_SUFFIXES)


def _sort_key(item: dict[str, Any]) -> tuple[str, str, int]:
    primary_ts = str(item.get("completed_at") or item.get("updated_at") or "")
    secondary_ts = str(item.get("started_at") or item.get("created_at") or "")
    try:
        item_id = int(item.get("id") or 0)
    except (TypeError, ValueError):
        item_id = 0
    return (primary_ts, secondary_ts, item_id)


def evaluate(
    check_runs: list[dict[str, Any]] | dict[str, Any] | None,
    commit_statuses: list[dict[str, Any]] | dict[str, Any] | None = None,
    exclude_names: set[str] | list[str] | None = None,
) -> dict[str, Any]:
    excluded = {name.strip().lower() for name in DEFAULT_EXCLUDE_NAMES}
    if exclude_names:
        excluded.update(name.strip().lower() for name in exclude_names if name.strip())

    raw_runs: list[Any]
    if isinstance(check_runs, dict):
        raw_runs = list(check_runs.get("check_runs") or [])
    else:
        raw_runs = list(check_runs or [])

    raw_statuses: list[Any]
    if isinstance(commit_statuses, dict):
        raw_statuses = list(commit_statuses.get("statuses") or [])
    else:
        raw_statuses = list(commit_statuses or [])

    latest_runs: dict[str, dict[str, Any]] = {}
    for run in raw_runs:
        if not isinstance(run, dict):
            continue
        name = str(run.get("name") or "").strip()
        if not name or _is_excluded_name(name, excluded):
            continue
        prev = latest_runs.get(name)
        if prev is None or _sort_key(run) >= _sort_key(prev):
            latest_runs[name] = run

    latest_statuses: dict[str, dict[str, Any]] = {}
    for status in raw_statuses:
        if not isinstance(status, dict):
            continue
        context = str(status.get("context") or "").strip()
        if not context or _is_excluded_name(context, excluded):
            continue
        prev = latest_statuses.get(context)
        if prev is None or _sort_key(status) >= _sort_key(prev):
            latest_statuses[context] = status

    passed_checks: list[str] = []
    failed_checks: list[str] = []
    pending_checks: list[str] = []

    for name, run in sorted(latest_runs.items()):
        run_status = str(run.get("status") or "").lower()
        conclusion = str(run.get("conclusion") or "").lower()
        if run_status != "completed":
            pending_checks.append(f"{name} ({run_status or 'pending'})")
        elif conclusion in PASSING_CONCLUSIONS:
            passed_checks.append(name)
        else:
            failed_checks.append(f"{name} ({conclusion or 'unknown'})")

    for context, status in sorted(latest_statuses.items()):
        state = str(status.get("state") or "").lower()
        if state == "pending":
            pending_checks.append(f"{context} (pending)")
        elif state == "success":
            passed_checks.append(context)
        else:
            failed_checks.append(f"{context} ({state or 'unknown'})")

    total = len(passed_checks) + len(failed_checks) + len(pending_checks)
    if total == 0:
        aggregate_state = "missing"
    elif pending_checks:
        aggregate_state = "pending"
    elif failed_checks:
        aggregate_state = "failure"
    else:
        aggregate_state = "success"

    return {
        "state": aggregate_state,
        "total_checks": total,
        "passed_checks": passed_checks,
        "failed_checks": failed_checks,
        "pending_checks": pending_checks,
    }


def write_github_output(path: str | Path, result: dict[str, Any]) -> None:
    delim = f"CHECKS_OUT_{os.getpid()}_{random.randint(0, 999999)}"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"state={result['state']}\n")
        fh.write(f"total_checks={result['total_checks']}\n")
        fh.write(f"failed_checks<<{delim}\n")
        fh.write(", ".join(result["failed_checks"]) + "\n")
        fh.write(f"{delim}\n")
        fh.write(f"pending_checks<<{delim}\n")
        fh.write(", ".join(result["pending_checks"]) + "\n")
        fh.write(f"{delim}\n")


def _load_json(path: str | None) -> Any:
    if not path or not Path(path).exists():
        return None
    raw = Path(path).read_text(encoding="utf-8").strip()
    if not raw:
        return None
    return json.loads(raw)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Aggregate GitHub Check Runs and Commit Statuses."
    )
    parser.add_argument(
        "--check-runs-json", required=True, help="Path to check-runs JSON"
    )
    parser.add_argument("--status-json", help="Path to commit status JSON")
    parser.add_argument(
        "--exclude-name",
        action="append",
        default=[],
        help="Additional check/status name to exclude (repeatable)",
    )
    parser.add_argument("--output-json", help="Write result JSON to PATH")
    parser.add_argument("--github-output", help="Append step outputs to PATH")
    args = parser.parse_args(argv)

    check_runs = _load_json(args.check_runs_json)
    commit_statuses = _load_json(args.status_json) if args.status_json else None

    result = evaluate(
        check_runs=check_runs,
        commit_statuses=commit_statuses,
        exclude_names=args.exclude_name,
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
