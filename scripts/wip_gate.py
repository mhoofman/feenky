#!/usr/bin/env python3
"""Shared WIP-cap gate for Feenky proposals and open non-Dependabot PRs.

Prevents autonomous agents from opening unbounded proposals or PRs during quiet
periods. Uses Python stdlib only and always exits 0 after evaluation with
structured JSON output.
"""

from __future__ import annotations

import argparse
import json
import os
import random
from pathlib import Path
from typing import Any

__all__ = [
    "DEFAULT_BRANCH_PREFIXES",
    "DEFAULT_PROPOSAL_LABEL",
    "DEFAULT_PR_LABELS",
    "evaluate",
    "is_dependabot_pr",
    "is_feenky_pr",
    "main",
    "write_github_output",
]

DEFAULT_PROPOSAL_LABEL = "feenky:proposal"
DEFAULT_BRANCH_PREFIXES = ("feenky/",)
DEFAULT_PR_LABELS = ("feenky:ready", "feenky:autofix")


def _extract_label_names(item: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for label in item.get("labels") or []:
        raw = label.get("name") if isinstance(label, dict) else label
        cleaned = str(raw or "").strip().lower()
        if cleaned:
            names.add(cleaned)
    return names


def _normalize_values(values: list[str] | set[str] | tuple[str, ...] | None) -> list[str]:
    result: list[str] = []
    if not values:
        return result
    for raw in values:
        for part in str(raw).split(","):
            cleaned = part.strip().lower()
            if cleaned:
                result.append(cleaned)
    return result


def is_dependabot_pr(pr: dict[str, Any]) -> bool:
    user = pr.get("user") or {}
    login = str(user.get("login") or "").strip().lower()
    if login == "dependabot[bot]":
        return True
    head = pr.get("head") or {}
    head_ref = str(head.get("ref") or "").strip().lower()
    return head_ref.startswith("dependabot/")


def is_feenky_pr(
    pr: dict[str, Any],
    *,
    branch_prefixes: list[str] | set[str] | tuple[str, ...] = DEFAULT_BRANCH_PREFIXES,
    feenky_actors: list[str] | set[str] | tuple[str, ...] | None = None,
    pr_labels: list[str] | set[str] | tuple[str, ...] = DEFAULT_PR_LABELS,
) -> bool:
    if str(pr.get("state") or "open").strip().lower() != "open":
        return False
    if is_dependabot_pr(pr):
        return False

    head = pr.get("head") or {}
    head_ref = str(head.get("ref") or "").strip().lower()
    prefixes = _normalize_values(branch_prefixes)
    if any(head_ref.startswith(prefix) for prefix in prefixes):
        return True

    user = pr.get("user") or {}
    login = str(user.get("login") or "").strip().lower()
    actors = set(_normalize_values(feenky_actors))
    if login and login in actors:
        return True

    labels = _extract_label_names(pr)
    target_labels = set(_normalize_values(pr_labels))
    return bool(labels & target_labels)


def evaluate(
    *,
    issues: list[dict[str, Any]] | None = None,
    prs: list[dict[str, Any]] | None = None,
    max_proposals: int = 3,
    max_open_prs: int = 1,
    proposal_label: str = DEFAULT_PROPOSAL_LABEL,
    branch_prefixes: list[str] | set[str] | tuple[str, ...] = DEFAULT_BRANCH_PREFIXES,
    feenky_actors: list[str] | set[str] | tuple[str, ...] | None = None,
    pr_labels: list[str] | set[str] | tuple[str, ...] = DEFAULT_PR_LABELS,
) -> dict[str, Any]:
    reasons: list[str] = []

    proposal_numbers: list[int] = []
    if issues is not None:
        target_label = str(proposal_label or DEFAULT_PROPOSAL_LABEL).strip().lower()
        for item in issues:
            if not isinstance(item, dict):
                continue
            if "pull_request" in item:
                continue
            if str(item.get("state") or "open").strip().lower() != "open":
                continue
            if target_label in _extract_label_names(item):
                number = item.get("number")
                if isinstance(number, int):
                    proposal_numbers.append(number)
        proposal_numbers.sort()
        prop_count = len(proposal_numbers)
        if max_proposals <= 0:
            reasons.append(f"Proposal WIP limit ({max_proposals}) disallows new proposals")
        elif prop_count >= max_proposals:
            reasons.append(
                f"Open proposal count ({prop_count}) has reached WIP limit ({max_proposals})"
            )
    else:
        prop_count = 0

    pr_numbers: list[int] = []
    if prs is not None:
        for pr in prs:
            if not isinstance(pr, dict):
                continue
            if is_feenky_pr(
                pr,
                branch_prefixes=branch_prefixes,
                feenky_actors=feenky_actors,
                pr_labels=pr_labels,
            ):
                number = pr.get("number")
                if isinstance(number, int):
                    pr_numbers.append(number)
        pr_numbers.sort()
        pr_count = len(pr_numbers)
        if max_open_prs <= 0:
            reasons.append(f"Open PR WIP limit ({max_open_prs}) disallows new PRs")
        elif pr_count >= max_open_prs:
            reasons.append(
                f"Open Feenky PR count ({pr_count}) has reached WIP limit ({max_open_prs})"
            )
    else:
        pr_count = 0

    if issues is None and prs is None:
        reasons.append("No issues or pull requests data provided to evaluate")

    return {
        "allowed": not reasons,
        "proposals": {
            "checked": issues is not None,
            "count": prop_count,
            "limit": max_proposals,
            "remaining": max(0, max_proposals - prop_count),
            "numbers": proposal_numbers,
        },
        "prs": {
            "checked": prs is not None,
            "count": pr_count,
            "limit": max_open_prs,
            "remaining": max(0, max_open_prs - pr_count),
            "numbers": pr_numbers,
        },
        "reasons": reasons,
    }


def write_github_output(path: str | Path, result: dict[str, Any]) -> None:
    delim = f"WIP_GATE_{os.getpid()}_{random.randint(0, 999999)}"
    allowed = "true" if result.get("allowed") else "false"
    proposals = result.get("proposals") or {}
    prs = result.get("prs") or {}
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"allowed={allowed}\n")
        fh.write(f"open_proposals={proposals.get('count', 0)}\n")
        fh.write(f"remaining_proposals={proposals.get('remaining', 0)}\n")
        fh.write(f"open_prs={prs.get('count', 0)}\n")
        fh.write(f"remaining_prs={prs.get('remaining', 0)}\n")
        fh.write(f"reasons<<{delim}\n")
        fh.writelines(f"{reason}\n" for reason in result.get("reasons") or [])
        fh.write(f"{delim}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Enforce WIP caps for open Feenky proposal issues and PRs."
    )
    parser.add_argument("--issues-json", help="Path to GitHub issues JSON list")
    parser.add_argument("--prs-json", help="Path to GitHub pull requests JSON list")
    parser.add_argument(
        "--max-proposals",
        type=int,
        default=3,
        help="Maximum open proposal issues allowed (default: 3)",
    )
    parser.add_argument(
        "--max-open-prs",
        type=int,
        default=1,
        help="Maximum open non-Dependabot Feenky PRs allowed (default: 1)",
    )
    parser.add_argument(
        "--proposal-label",
        default=DEFAULT_PROPOSAL_LABEL,
        help=f"Label identifying proposal issues (default: {DEFAULT_PROPOSAL_LABEL})",
    )
    parser.add_argument(
        "--branch-prefix",
        action="append",
        help="Branch prefix identifying Feenky PRs (default: feenky/)",
    )
    parser.add_argument(
        "--feenky-actor",
        action="append",
        help="Bot/user login identifying Feenky PRs (repeatable or comma-separated)",
    )
    parser.add_argument(
        "--pr-label",
        action="append",
        help="Label identifying Feenky PRs (default: feenky:ready, feenky:autofix)",
    )
    parser.add_argument("--output-json", help="Write gate result JSON to PATH")
    parser.add_argument("--github-output", help="Append step outputs to PATH")
    args = parser.parse_args(argv)

    issues = (
        json.loads(Path(args.issues_json).read_text(encoding="utf-8"))
        if args.issues_json
        else None
    )
    prs = (
        json.loads(Path(args.prs_json).read_text(encoding="utf-8"))
        if args.prs_json
        else None
    )

    result = evaluate(
        issues=issues,
        prs=prs,
        max_proposals=args.max_proposals,
        max_open_prs=args.max_open_prs,
        proposal_label=args.proposal_label,
        branch_prefixes=args.branch_prefix or DEFAULT_BRANCH_PREFIXES,
        feenky_actors=args.feenky_actor,
        pr_labels=args.pr_label or DEFAULT_PR_LABELS,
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
