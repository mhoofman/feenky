#!/usr/bin/env python3
"""Post-merge cleanup for sibling Dependabot PRs using Python stdlib only."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

import dependabot_metadata  # noqa: E402

NEEDS_HUMAN_LABELS = {"dependabot:needs-human", "security:needs-human"}
CONFLICT_ERROR_REGEX = re.compile(
    r"422|conflict|cannot be rebased|could not be rebased|not mergeable|dirty",
    re.IGNORECASE,
)
DEPENDABOT_LOGIN = "dependabot[bot]"
NUMERIC_CORE_REGEX = re.compile(r"^\d+(?:\.\d+)*$")


def _strip_v(version: str) -> str:
    cleaned = str(version or "").strip()
    if len(cleaned) >= 2 and cleaned[0] in ("v", "V") and cleaned[1].isdigit():
        return cleaned[1:]
    return cleaned


def _parse_version(raw: str) -> tuple[list[int], list[str]] | None:
    cleaned = _strip_v(raw)
    if not cleaned:
        return None
    # Drop build metadata (+build.123)
    without_build = cleaned.split("+", 1)[0]
    if "-" in without_build:
        core, prerelease = without_build.split("-", 1)
        pre_parts = prerelease.split(".")
    else:
        core = without_build
        pre_parts = []

    if not NUMERIC_CORE_REGEX.match(core):
        return None

    core_nums = [int(part) for part in core.split(".")]
    return (core_nums, pre_parts)


def _compare_prerelease(left: list[str], right: list[str]) -> int:
    if not left and not right:
        return 0
    if left and not right:
        return -1
    if not left and right:
        return 1

    for a, b in zip(left, right, strict=False):
        if a == b:
            continue
        a_num = a.isdigit()
        b_num = b.isdigit()
        if a_num and b_num:
            return -1 if int(a) < int(b) else 1
        if a_num and not b_num:
            return -1
        if not a_num and b_num:
            return 1
        return -1 if a < b else 1

    if len(left) == len(right):
        return 0
    return -1 if len(left) < len(right) else 1


def version_lte(left: str, right: str) -> bool:
    clean_left = _strip_v(left)
    clean_right = _strip_v(right)
    if not clean_left or not clean_right:
        return False

    parsed_left = _parse_version(clean_left)
    parsed_right = _parse_version(clean_right)
    if parsed_left is None or parsed_right is None:
        return clean_left == clean_right

    left_core, left_pre = parsed_left
    right_core, right_pre = parsed_right

    max_len = max(len(left_core), len(right_core))
    left_padded = left_core + [0] * (max_len - len(left_core))
    right_padded = right_core + [0] * (max_len - len(right_core))

    if left_padded != right_padded:
        return left_padded < right_padded

    return _compare_prerelease(left_pre, right_pre) <= 0


def superseded(
    merged_eco: str,
    merged_deps: dict[str, str],
    sibling_eco: str,
    sibling_deps: list[dict[str, Any]],
) -> bool:
    if not merged_eco or sibling_eco != merged_eco:
        return False
    if not sibling_deps or not merged_deps:
        return False

    for dep in sibling_deps:
        name = str(dep.get("name") or "").lower()
        merged_ver = merged_deps.get(name)
        if not merged_ver:
            return False
        if not version_lte(str(dep.get("new_version") or ""), merged_ver):
            return False
    return True


def plan(
    merged_pr: dict[str, Any],
    open_prs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged_number = int(merged_pr.get("number") or 0)
    merged_eco = str(merged_pr.get("package_ecosystem") or "")
    merged_deps: dict[str, str] = {}
    for dep in merged_pr.get("dependencies") or []:
        name = str(dep.get("name") or "").lower()
        if name:
            merged_deps[name] = str(dep.get("new_version") or "")

    actions: list[dict[str, Any]] = []
    for pr in open_prs or []:
        number = int(pr.get("number") or 0)
        if number == merged_number:
            continue
        if str(pr.get("user_login") or "") != DEPENDABOT_LOGIN:
            continue

        sibling_meta = pr.get("parsed_metadata") or {}
        sibling_eco = str(sibling_meta.get("package_ecosystem") or "")
        sibling_deps = list(sibling_meta.get("dependencies") or [])

        if superseded(
            merged_eco=merged_eco,
            merged_deps=merged_deps,
            sibling_eco=sibling_eco,
            sibling_deps=sibling_deps,
        ):
            actions.append(
                {
                    "action": "close_superseded",
                    "pr_number": number,
                    "reason": f"Superseded by #{merged_number}",
                }
            )
            continue

        labels = set(pr.get("labels") or [])
        if labels & NEEDS_HUMAN_LABELS:
            continue

        mergeable_state = str(pr.get("mergeable_state") or "")
        if merged_eco and sibling_eco == merged_eco:
            actions.append(
                {
                    "action": "rebase",
                    "pr_number": number,
                    "reason": f"Same ecosystem ({merged_eco}) updated by #{merged_number}",
                }
            )
        elif mergeable_state in ("dirty", "behind"):
            actions.append(
                {
                    "action": "rebase",
                    "pr_number": number,
                    "reason": f"Branch is {mergeable_state} after #{merged_number}",
                }
            )

    return actions


def gh_capture(*args: str) -> tuple[str, str, int]:
    proc = subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
        check=False,
    )
    return (proc.stdout, proc.stderr, proc.returncode)


def gh_json(*args: str) -> Any:
    stdout, stderr, rc = gh_capture(*args)
    if rc != 0:
        print(
            f"gh {' '.join(args)} failed (exit {rc}): {stderr}",
            file=sys.stderr,
        )
        return None
    stripped = stdout.strip()
    if not stripped:
        return None
    return json.loads(stripped)


def gh_exec(*args: str) -> bool:
    stdout, stderr, rc = gh_capture(*args)
    if rc != 0:
        print(
            f"gh {' '.join(args)} failed (exit {rc}): {stderr} {stdout}",
            file=sys.stderr,
        )
        return False
    return True


def fetch_open_dependabot_prs(repo: str) -> list[dict[str, Any]]:
    raw_prs = gh_json("api", f"repos/{repo}/pulls?state=open&per_page=100") or []
    result: list[dict[str, Any]] = []
    for summary in raw_prs:
        if (summary.get("user") or {}).get("login") != DEPENDABOT_LOGIN:
            continue
        number = summary["number"]
        pr = gh_json("api", f"repos/{repo}/pulls/{number}") or summary
        commits = (
            gh_json("api", f"repos/{repo}/pulls/{number}/commits?per_page=100") or []
        )
        head_commit_msg = ""
        if commits:
            # Prefer the last commit containing updated-dependencies:
            for commit in reversed(commits):
                msg = str((commit.get("commit") or {}).get("message") or "")
                if "updated-dependencies:" in msg:
                    head_commit_msg = msg
                    break
            if not head_commit_msg:
                head_commit_msg = str(
                    (commits[-1].get("commit") or {}).get("message") or ""
                )
        parsed = dependabot_metadata.parse(pr=pr, commit_message=head_commit_msg)
        result.append(
            {
                "number": number,
                "user_login": str((pr.get("user") or {}).get("login") or ""),
                "head_ref": str((pr.get("head") or {}).get("ref") or ""),
                "labels": [
                    str(label.get("name") or "") for label in (pr.get("labels") or [])
                ],
                "mergeable_state": str(pr.get("mergeable_state") or ""),
                "parsed_metadata": parsed,
            }
        )
    return result


def execute(
    actions: list[dict[str, Any]],
    repo: str | None = None,
    dry_run: bool = False,
) -> None:
    repo_val = repo if repo is not None else os.environ.get("GITHUB_REPOSITORY", "")
    repo_args = ["-R", repo_val] if repo_val else []

    for item in actions or []:
        pr_number = item["pr_number"]
        action = item["action"]
        reason = item["reason"]
        if action == "close_superseded":
            if dry_run:
                print(
                    f"[DRY RUN] Would comment & close superseded PR #{pr_number}: {reason}"
                )
            else:
                print(f"Closing superseded PR #{pr_number}: {reason}")
                gh_exec(
                    "pr",
                    "comment",
                    str(pr_number),
                    *repo_args,
                    "--body",
                    f"Closing automatically: {reason}.",
                )
                gh_exec("pr", "close", str(pr_number), *repo_args)
        elif action == "rebase":
            if dry_run:
                print(
                    f"[DRY RUN] Would rebase PR #{pr_number} via gh pr update-branch --rebase: {reason}"
                )
            else:
                print(
                    f"Rebasing PR #{pr_number} via gh pr update-branch --rebase: {reason}"
                )
                stdout, stderr, rc = gh_capture(
                    "pr",
                    "update-branch",
                    str(pr_number),
                    *repo_args,
                    "--rebase",
                )
                if rc != 0:
                    combined = f"{stderr} {stdout}".strip()
                    if CONFLICT_ERROR_REGEX.search(combined):
                        print(
                            f"Skipping rebase for PR #{pr_number} "
                            f"(merge conflict; yielding to Dependabot auto-rebase): {combined}"
                        )
                    else:
                        print(
                            f"gh pr update-branch {pr_number} {' '.join(repo_args)} "
                            f"--rebase failed (exit {rc}): {combined}",
                            file=sys.stderr,
                        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Post-merge cleanup for sibling Dependabot PRs."
    )
    parser.add_argument("--merged-pr", type=int, required=True, help="Merged PR number")
    parser.add_argument(
        "--metadata-json", required=True, help="Path to merged PR metadata JSON"
    )
    parser.add_argument(
        "--repo",
        default=os.environ.get("GITHUB_REPOSITORY", ""),
        help="GitHub repository (defaults to GITHUB_REPOSITORY)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned actions without modifying PRs",
    )
    args = parser.parse_args(argv)

    if not args.repo:
        print(
            "Option --repo (or GITHUB_REPOSITORY) is required",
            file=sys.stderr,
        )
        return 1

    metadata = json.loads(Path(args.metadata_json).read_text(encoding="utf-8"))
    merged_pr = {
        "number": args.merged_pr,
        "package_ecosystem": metadata.get("package_ecosystem", ""),
        "dependencies": metadata.get("dependencies", []),
    }

    open_prs = fetch_open_dependabot_prs(args.repo)
    actions = plan(merged_pr=merged_pr, open_prs=open_prs)
    print(json.dumps(actions, indent=2))
    execute(actions=actions, repo=args.repo, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
