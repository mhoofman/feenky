#!/usr/bin/env python3
"""Extract structured metadata from a Dependabot PR using Python stdlib only."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

REMEDIATION_MARKER = "<!-- dependabot-agent:remediation-attempt -->"

UPDATE_TYPE_PRIORITY = {
    "version-update:semver-major": 3,
    "version-update:semver-minor": 2,
    "version-update:semver-patch": 1,
}

ECOSYSTEM_REGEX = re.compile(r"^dependabot[/-]([^/-]+)")
UPDATE_REQUIREMENT_REGEX = re.compile(
    r"\b[Uu]pdate .* requirement from \S*? ?(?P<from>v?\d\S*) to \S*? ?(?P<to>v?\d\S*)"
)
BUMP_REGEX = re.compile(
    r"^Bumps .* from (?P<from>v?\d[^ ]*) to (?P<to>v?\d[^ ]*)\.$", re.MULTILINE
)
YAML_BLOCK_REGEX = re.compile(
    r"^---[ \t]*\r?\n(?P<dependencies>.*?)\r?\n\.\.\.[ \t]*$", re.MULTILINE | re.DOTALL
)
UPDATES_LINK_REGEX = re.compile(
    r"^Updates `(?P<name>\S+)` (?:from (?P<from>\S+) )?to (?P<to>\S+)$", re.MULTILINE
)
GROUP_LINE_REGEX = re.compile(r"dependency-group:\s*(?P<name>\S+)")


def _unquote_yaml_scalar(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return value[1:-1].replace("''", "'")
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        inner = value[1:-1]
        try:
            decoded = json.loads(f'"{inner}"')
            if isinstance(decoded, str):
                return decoded
        except json.JSONDecodeError:
            pass
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return value


def extract_yaml_dependencies(commit_message: str) -> list[dict[str, str]]:
    match = YAML_BLOCK_REGEX.search(commit_message or "")
    if not match:
        return []

    block = match.group("dependencies")
    deps: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    in_updated_deps = False

    for raw_line in block.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        if not in_updated_deps:
            if stripped == "updated-dependencies:":
                in_updated_deps = True
            continue

        # A new top-level key (no indentation and not a list item) ends the section.
        if not raw_line[0].isspace() and not stripped.startswith("-"):
            break

        if stripped.startswith("-"):
            after_dash = stripped[1:].strip()
            current = {}
            deps.append(current)
            if after_dash and ":" in after_dash:
                key, val = after_dash.split(":", 1)
                current[_unquote_yaml_scalar(key)] = _unquote_yaml_scalar(val)
        elif current is not None and ":" in stripped:
            key, val = stripped.split(":", 1)
            current[_unquote_yaml_scalar(key)] = _unquote_yaml_scalar(val)

    return [entry for entry in deps if entry]


def extract_package_ecosystem(head_ref: str) -> str:
    match = ECOSYSTEM_REGEX.match(str(head_ref or ""))
    return match.group(1) if match else ""


def extract_fallback_versions(commit_message: str, title: str) -> tuple[str, str]:
    msg = str(commit_message or "")
    bump_match = BUMP_REGEX.search(msg)
    first_line = msg.splitlines()[0] if msg else ""
    update_match = UPDATE_REQUIREMENT_REGEX.search(first_line)
    title_match = None
    if not bump_match and not update_match and title:
        title_match = UPDATE_REQUIREMENT_REGEX.search(str(title))

    chosen = bump_match or update_match or title_match
    if not chosen:
        return ("", "")
    return (chosen.group("from"), chosen.group("to"))


def parse_metadata_links(commit_message: str) -> dict[str, list[dict[str, str]]]:
    updates: dict[str, list[dict[str, str]]] = {}
    for match in UPDATES_LINK_REGEX.finditer(str(commit_message or "")):
        name = match.group("name")
        updates.setdefault(name, []).append(
            {
                "prev_version": match.group("from") or "",
                "new_version": match.group("to") or "",
            }
        )
    return updates


def _strip_v_prefix(version: str) -> str:
    cleaned = str(version or "").strip()
    if len(cleaned) >= 2 and cleaned[0] in ("v", "V") and cleaned[1].isdigit():
        return cleaned[1:]
    return cleaned


def calculate_update_type(prev_version: str, new_version: str) -> str:
    prev_str = str(prev_version or "").strip()
    next_str = str(new_version or "").strip()
    if not prev_str or not next_str or prev_str == next_str:
        return ""

    prev_parts = _strip_v_prefix(prev_str).split(".")
    next_parts = _strip_v_prefix(next_str).split(".")

    if prev_parts[0] != next_parts[0]:
        return "version-update:semver-major"
    if len(prev_parts) < 2 or len(next_parts) < 2 or prev_parts[1] != next_parts[1]:
        return "version-update:semver-minor"
    return "version-update:semver-patch"


def major_changed(prev_version: str, new_version: str) -> bool:
    prev_str = str(prev_version or "").strip()
    next_str = str(new_version or "").strip()
    if not prev_str or not next_str:
        return False

    prev_major = _strip_v_prefix(prev_str).split(".")[0]
    next_major = _strip_v_prefix(next_str).split(".")[0]
    return prev_major != next_major


def _higher_update_type(first: str, second: str) -> str:
    p1 = UPDATE_TYPE_PRIORITY.get(first, 0)
    p2 = UPDATE_TYPE_PRIORITY.get(second, 0)
    if p2 > p1:
        return second
    return first or second


def highest_update_type(dependencies: list[dict[str, Any]]) -> str:
    candidates = [
        str(dep.get("update_type") or "")
        for dep in dependencies
        if str(dep.get("update_type") or "") in UPDATE_TYPE_PRIORITY
    ]
    if not candidates:
        return "unknown"
    return max(candidates, key=lambda ut: UPDATE_TYPE_PRIORITY[ut])


def match_alerts(alerts: list[Any], dep_names: list[str]) -> list[dict[str, Any]]:
    if not dep_names:
        return []
    wanted = {name.lower() for name in dep_names}
    matched: list[dict[str, Any]] = []
    for alert in alerts or []:
        if not isinstance(alert, dict):
            continue
        state = alert.get("state")
        if state is not None and str(state).lower() != "open":
            continue
        pkg_name = str(
            ((alert.get("dependency") or {}).get("package") or {}).get("name") or ""
        ).lower()
        if pkg_name in wanted:
            matched.append(alert)
    return matched


def parse(
    pr: dict[str, Any],
    commit_message: str,
    alerts: list[Any] | None = None,
    comments: list[Any] | None = None,
) -> dict[str, Any]:
    head_ref = str((pr.get("head") or {}).get("ref") or "")
    title = str(pr.get("title") or "")
    body = str(pr.get("body") or "")
    labels = [
        str(label.get("name") or "") if isinstance(label, dict) else str(label)
        for label in (pr.get("labels") or [])
    ]

    package_ecosystem = extract_package_ecosystem(head_ref)
    yaml_deps = extract_yaml_dependencies(commit_message)
    fallback_prev, fallback_next = extract_fallback_versions(commit_message, title)
    metadata_links = parse_metadata_links(commit_message)
    group_match = GROUP_LINE_REGEX.search(str(commit_message or ""))
    group_from_msg = group_match.group("name") if group_match else ""

    name_counters: dict[str, int] = {}
    dependencies: list[dict[str, str]] = []

    for index, entry in enumerate(yaml_deps):
        name = str(entry.get("dependency-name") or "")
        name_index = name_counters.get(name, 0)
        name_counters[name] = name_index + 1

        links_for_name = metadata_links.get(name) or []
        link = links_for_name[name_index] if name_index < len(links_for_name) else {}

        prev_version = str(link.get("prev_version") or "")
        if not prev_version and index == 0:
            prev_version = fallback_prev

        new_version = str(entry.get("dependency-version") or "")
        if not new_version:
            new_version = str(link.get("new_version") or "")
        if not new_version and index == 0:
            new_version = fallback_next

        yaml_update_type = str(entry.get("update-type") or "")
        computed_update_type = calculate_update_type(prev_version, new_version)
        update_type = _higher_update_type(yaml_update_type, computed_update_type)

        dependencies.append(
            {
                "name": name,
                "prev_version": prev_version,
                "new_version": new_version,
                "update_type": update_type,
                "dependency_type": str(entry.get("dependency-type") or ""),
                "dependency_group": str(entry.get("dependency-group") or ""),
            }
        )

    dep_names = list(
        dict.fromkeys(dep["name"] for dep in dependencies if dep["name"])
    )
    dependency_group = next(
        (dep["dependency_group"] for dep in dependencies if dep["dependency_group"]),
        group_from_msg,
    )
    top_update_type = highest_update_type(dependencies)
    has_major = any(
        dep["update_type"] == "version-update:semver-major"
        or major_changed(dep["prev_version"], dep["new_version"])
        for dep in dependencies
    )
    maintainer_changes = "Maintainer changes" in body

    matched_alerts = match_alerts(alerts or [], dep_names)
    alert_state = "open" if matched_alerts else ""
    ghsa_ids = list(
        dict.fromkeys(
            str((a.get("security_advisory") or {}).get("ghsa_id") or "")
            for a in matched_alerts
            if str((a.get("security_advisory") or {}).get("ghsa_id") or "")
        )
    )
    cvss_scores = [
        float(((a.get("security_advisory") or {}).get("cvss") or {}).get("score") or 0.0)
        for a in matched_alerts
    ]
    max_cvss = max(cvss_scores) if cvss_scores else 0.0

    is_security_update = (
        bool(matched_alerts)
        or any(label.lower() == "security" for label in labels)
        or dependency_group.endswith("-security")
    )
    needs_human_label = (
        "security:needs-human" if is_security_update else "dependabot:needs-human"
    )
    remediation_attempts = sum(
        1
        for comment in (comments or [])
        if isinstance(comment, dict)
        and REMEDIATION_MARKER in str(comment.get("body") or "")
    )

    return {
        "package_ecosystem": package_ecosystem,
        "dependencies": dependencies,
        "dependency_names": ",".join(dep_names),
        "dependency_group": dependency_group,
        "update_type": top_update_type,
        "has_major": has_major,
        "maintainer_changes": maintainer_changes,
        "alert_state": alert_state,
        "ghsa_ids": ",".join(ghsa_ids),
        "max_cvss": max_cvss,
        "is_security_update": is_security_update,
        "needs_human_label": needs_human_label,
        "remediation_attempts": remediation_attempts,
    }


def _format_output_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return re.sub(r"[\r\n]+", " ", str(value))


def write_github_output(path: str | Path, metadata: dict[str, Any]) -> None:
    keys = [
        "package_ecosystem",
        "dependency_names",
        "dependency_group",
        "update_type",
        "has_major",
        "maintainer_changes",
        "alert_state",
        "ghsa_ids",
        "max_cvss",
        "is_security_update",
        "needs_human_label",
        "remediation_attempts",
    ]
    with open(path, "a", encoding="utf-8") as fh:
        for key in keys:
            fh.write(f"{key}={_format_output_value(metadata.get(key, ''))}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract structured metadata from a Dependabot PR."
    )
    parser.add_argument("--pr-json", required=True, help="Path to PR JSON file")
    parser.add_argument(
        "--commit-message-file", required=True, help="Path to commit message file"
    )
    parser.add_argument("--alerts-json", help="Path to open Dependabot alerts JSON")
    parser.add_argument("--comments-json", help="Path to PR comments JSON")
    parser.add_argument("--output-json", help="Write structured metadata JSON to PATH")
    parser.add_argument("--github-output", help="Append step outputs to PATH")
    args = parser.parse_args(argv)

    pr = json.loads(Path(args.pr_json).read_text(encoding="utf-8"))
    commit_message = Path(args.commit_message_file).read_text(encoding="utf-8")

    alerts: list[Any] = []
    if args.alerts_json and Path(args.alerts_json).exists():
        raw = Path(args.alerts_json).read_text(encoding="utf-8").strip()
        if raw:
            parsed_alerts = json.loads(raw)
            if isinstance(parsed_alerts, list):
                alerts = parsed_alerts

    comments: list[Any] = []
    if args.comments_json and Path(args.comments_json).exists():
        raw = Path(args.comments_json).read_text(encoding="utf-8").strip()
        if raw:
            parsed_comments = json.loads(raw)
            if isinstance(parsed_comments, list):
                comments = parsed_comments

    metadata = parse(
        pr=pr,
        commit_message=commit_message,
        alerts=alerts,
        comments=comments,
    )

    rendered = json.dumps(metadata, indent=2) + "\n"
    if args.output_json:
        Path(args.output_json).write_text(rendered, encoding="utf-8")
    if args.github_output:
        write_github_output(args.github_output, metadata)
    if not args.output_json:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
