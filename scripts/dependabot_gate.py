#!/usr/bin/env python3
"""Universal supply-chain policy gate for Dependabot PRs and remediation commits.

Contains zero project-specific paths, package names, or ecosystem config checks.
Always exits 0 after evaluation with structured JSON output so workflows can
route failures cleanly to human escalation.
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import posixpath
import random
import re
from pathlib import Path
from typing import Any

VALID_MODES = ("merge", "remediation")
VALID_SEMVER_MODES = ("patch", "minor", "llm")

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

WORKFLOW_FILE_REGEX = re.compile(r"^\.github/workflows/[^/]+\.ya?ml$")

MANIFEST_LOCK_PATTERNS = (
    "*lock*",
    "Gemfile",
    "*.gemspec",
    "package.json",
    ".npmrc",
    ".yarnrc.yml",
    "go.mod",
    "go.sum",
    "Cargo.toml",
    "pyproject.toml",
    "requirements*.txt",
    "constraints*.txt",
    "Pipfile",
    "setup.cfg",
    "composer.json",
    "mix.exs",
    "pom.xml",
    "build.gradle*",
    "libs.versions.toml",
    "*.csproj",
    "Directory.Packages.props",
    "pubspec.yaml",
    "Package.swift",
    "Package.resolved",
    "*Dockerfile*",
    "*.tf",
)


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


def _matches_manifest_pattern(basename: str) -> bool:
    return any(fnmatch.fnmatch(basename, pattern) for pattern in MANIFEST_LOCK_PATTERNS)


def _is_companion_subpath(path: str, base_dir: str) -> bool:
    if base_dir:
        prefix = f"{base_dir}/"
        if not path.startswith(prefix):
            return False
        rel = path[len(prefix) :]
    else:
        rel = path
    return rel == "config/importmap.rb" or rel.startswith("vendor/javascript/")


def _is_any_companion_subpath(path: str) -> bool:
    return (
        path == "config/importmap.rb"
        or path.endswith("/config/importmap.rb")
        or path.startswith("vendor/javascript/")
        or "/vendor/javascript/" in path
    )


def _derive_base_dirs(original_files: set[str]) -> set[str]:
    if not original_files:
        return {""}

    dirs: set[str] = set()
    for orig in original_files:
        if orig == "config/importmap.rb":
            dirs.add("")
        elif orig.endswith("/config/importmap.rb"):
            dirs.add(orig[: -len("/config/importmap.rb")])
        elif orig.startswith("vendor/javascript/"):
            dirs.add("")
        elif "/vendor/javascript/" in orig:
            dirs.add(orig.split("/vendor/javascript/", 1)[0])
        else:
            dirs.add(posixpath.dirname(orig))
    return dirs


def _check_semver(metadata: dict[str, Any], auto_merge_semver: str) -> list[str]:
    if auto_merge_semver == "llm":
        return []

    deps = metadata.get("dependencies") or []
    dep_types = [
        str(dep.get("update_type") or "")
        for dep in deps
        if isinstance(dep, dict)
    ]
    top_type = str(metadata.get("update_type") or "")
    has_major = (
        metadata.get("has_major") is True
        or top_type == "version-update:semver-major"
        or "version-update:semver-major" in dep_types
    )
    has_minor = (
        top_type == "version-update:semver-minor"
        or "version-update:semver-minor" in dep_types
    )

    if auto_merge_semver == "minor":
        if has_major:
            return ["Update includes a semver-major version bump (auto_merge_semver=minor)"]
        return []

    if auto_merge_semver == "patch":
        reasons: list[str] = []
        if has_major:
            reasons.append("Update includes a semver-major version bump (auto_merge_semver=patch)")
        if has_minor:
            reasons.append("Update includes a semver-minor version bump (auto_merge_semver=patch)")
        return reasons

    return []


def _check_control_plane(
    path: str,
    mode: str,
    metadata: dict[str, Any],
    non_dependabot_commits: int,
    remediation_attempts: int,
) -> tuple[bool, str | None]:
    """Return (is_control_plane_handled, error_reason_or_none)."""
    if not is_control_plane_path(path):
        return (False, None)

    if (
        mode == "merge"
        and non_dependabot_commits == 0
        and remediation_attempts == 0
        and str(metadata.get("package_ecosystem") or "") == "github_actions"
        and WORKFLOW_FILE_REGEX.match(path)
    ):
        return (True, None)

    return (True, f"Protected control-plane path modified: {path}")


def evaluate(
    mode: str,
    metadata: dict[str, Any],
    changed_files: list[str],
    original_files: list[str] | None = None,
    non_dependabot_commits: int = 0,
    auto_merge_semver: str = "minor",
) -> dict[str, Any]:
    reasons: list[str] = []

    if mode not in VALID_MODES:
        reasons.append(
            f"Invalid gate mode: {mode!r} (expected one of {', '.join(VALID_MODES)})"
        )
    if auto_merge_semver not in VALID_SEMVER_MODES:
        reasons.append(
            f"Invalid auto_merge_semver: {auto_merge_semver!r} "
            f"(expected one of {', '.join(VALID_SEMVER_MODES)})"
        )

    files = list(
        dict.fromkeys(norm for f in (changed_files or []) if (norm := normalize_path(f)))
    )
    orig_set = {
        norm for f in (original_files or []) if (norm := normalize_path(f))
    }

    if not files:
        reasons.append("No changed files detected")

    if auto_merge_semver in VALID_SEMVER_MODES:
        reasons.extend(_check_semver(metadata, auto_merge_semver))

    try:
        remediation_attempts = int(metadata.get("remediation_attempts") or 0)
    except (TypeError, ValueError):
        remediation_attempts = 0

    unmodified_dependabot = (
        mode == "merge"
        and non_dependabot_commits == 0
        and remediation_attempts == 0
    )
    base_dirs = _derive_base_dirs(orig_set)

    for path in files:
        if is_traversal_path(path):
            reasons.append(f"Disallowed path traversal or absolute path: {path}")
            continue

        handled, cp_reason = _check_control_plane(
            path=path,
            mode=mode,
            metadata=metadata,
            non_dependabot_commits=non_dependabot_commits,
            remediation_attempts=remediation_attempts,
        )
        if handled:
            if cp_reason:
                reasons.append(cp_reason)
            continue

        if unmodified_dependabot:
            continue

        if mode == "remediation":
            if path in orig_set:
                continue
            file_dir = posixpath.dirname(path)
            basename = posixpath.basename(path)
            in_companion_dir = file_dir in base_dirs and _matches_manifest_pattern(basename)
            in_companion_subpath = any(
                _is_companion_subpath(path, base_dir) for base_dir in base_dirs
            )
            if not (in_companion_dir or in_companion_subpath):
                reasons.append(
                    f"Remediation modified file outside permitted manifest/lockfile scope: {path}"
                )
        elif mode == "merge":
            # Post-remediation or PR with non-dependabot[bot] commits
            if path in orig_set:
                continue
            basename = posixpath.basename(path)
            if _matches_manifest_pattern(basename) or _is_any_companion_subpath(path):
                continue
            reasons.append(
                f"Non-Dependabot commit modified file outside universal manifest/lockfile scope: {path}"
            )

    deduped_reasons = list(dict.fromkeys(reasons))
    return {
        "passed": not deduped_reasons,
        "mode": mode,
        "reasons": deduped_reasons,
    }


def write_github_output(path: str | Path, result: dict[str, Any]) -> None:
    delim = f"GATE_OUT_{os.getpid()}_{random.randint(0, 999999)}"
    passed = "true" if result.get("passed") else "false"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(f"passed={passed}\n")
        fh.write(f"reasons<<{delim}\n")
        for reason in result.get("reasons") or []:
            fh.write(f"{reason}\n")
        fh.write(f"{delim}\n")


def _read_lines(path: str | None) -> list[str]:
    if not path or not Path(path).exists():
        return []
    return Path(path).read_text(encoding="utf-8").splitlines()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Universal policy gate for Dependabot PRs and remediation commits."
    )
    parser.add_argument("--mode", required=True, help="Gate mode: merge or remediation")
    parser.add_argument("--metadata-json", required=True, help="Path to metadata JSON")
    parser.add_argument(
        "--changed-files-file",
        required=True,
        help="Path to newline-separated changed files list",
    )
    parser.add_argument(
        "--original-files-file",
        help="Path to newline-separated files originally modified by dependabot[bot]",
    )
    parser.add_argument(
        "--non-dependabot-commits",
        type=int,
        default=0,
        help="Count of non-dependabot[bot] commits",
    )
    parser.add_argument(
        "--auto-merge-semver",
        default="minor",
        help="Semver auto-merge policy: patch, minor (default), or llm",
    )
    parser.add_argument("--output-json", help="Write gate result JSON to PATH")
    parser.add_argument("--github-output", help="Append step outputs to PATH")
    args = parser.parse_args(argv)

    metadata = json.loads(Path(args.metadata_json).read_text(encoding="utf-8"))
    changed_files = _read_lines(args.changed_files_file)
    original_files = (
        _read_lines(args.original_files_file) if args.original_files_file else None
    )

    result = evaluate(
        mode=args.mode,
        metadata=metadata,
        changed_files=changed_files,
        original_files=original_files,
        non_dependabot_commits=args.non_dependabot_commits,
        auto_merge_semver=args.auto_merge_semver,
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
