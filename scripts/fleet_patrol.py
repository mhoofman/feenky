#!/usr/bin/env python3
"""Collect cross-repo Feenky Fleet Patrol health metrics and render digests."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

DEFAULT_FEENKY_REPO = "mhoofman/feenky"
DEFAULT_FLEET_REPOS = (
    "mhoofman/feenky",
    "mhoofman/playtubes",
    "mhoofman/live_timing",
)
NEEDS_HUMAN_LABELS = frozenset(
    {
        "needs-human",
        "dependabot:needs-human",
        "security:needs-human",
    }
)
DEPENDABOT_LOGINS = frozenset({"dependabot[bot]", "app/dependabot"})
MAX_SNS_MESSAGE_CHARS = 60000
MAX_SNS_SUBJECT_CHARS = 99
MAX_ISSUE_PAGES = 5

_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SHA40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_SEMVER_TAG_RE = re.compile(r"^v\d+\.\d+\.\d+$")
_FLOATING_MAJOR_TAG_RE = re.compile(r"^v\d+$")
_SEVERITY_KEYS = ("critical", "high", "medium", "low")


def parse_bool(value: str | bool | None, default: bool = False) -> bool:
    """Parse common boolean strings cleanly."""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    norm = str(value).strip().lower()
    if norm in {"1", "true", "yes", "on"}:
        return True
    if norm in {"0", "false", "no", "off"}:
        return False
    return default


def parse_repos(raw: str) -> list[str]:
    """Parse and validate comma/whitespace-separated owner/repo identifiers."""
    if not raw or not raw.strip():
        return []
    repos: list[str] = []
    seen: set[str] = set()
    for token in re.split(r"[\s,]+", raw.strip()):
        if not token:
            continue
        if not _REPO_RE.fullmatch(token):
            raise ValueError(f"Invalid repository identifier {token!r} (expected owner/repo)")
        key = token.lower()
        if key not in seen:
            seen.add(key)
            repos.append(token)
    return repos


def select_latest_semver_tag(tags: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    """Return (tag_name, commit_sha) for the latest stable vX.Y.Z tag.

    Ignores floating major tags like `v1` and prereleases containing `-`.
    Falls back to the first non-floating `v*` tag if no stable vX.Y.Z tag exists.
    """
    fallback: tuple[str, str | None] | None = None
    for tag in tags:
        if not isinstance(tag, dict):
            continue
        name = str(tag.get("name") or "").strip()
        if not name or _FLOATING_MAJOR_TAG_RE.fullmatch(name):
            continue
        commit = tag.get("commit")
        sha = str(commit.get("sha") or "").strip() if isinstance(commit, dict) else ""
        sha_val = sha or None
        if _SEMVER_TAG_RE.fullmatch(name):
            return name, sha_val
        if fallback is None and name.startswith("v") and "-" not in name:
            fallback = (name, sha_val)
    if fallback is not None:
        return fallback
    return None, None


def _compile_feenky_uses_re(feenky_repo: str) -> re.Pattern[str]:
    escaped = re.escape(feenky_repo.strip())
    return re.compile(
        rf"""^\s*(?:-\s*)?uses:\s*['"]?({escaped}/(?:\.github/workflows/[^\s@'"]+|actions/[^\s@'"]+))@([^\s#'"]+)['"]?(?:\s*#\s*(.*))?\s*$"""
    )


def extract_feenky_workflow_refs(
    workflow_filename: str,
    content: str,
    feenky_repo: str = DEFAULT_FEENKY_REPO,
    latest_feenky_sha: str = "",
    latest_feenky_tag: str = "",
) -> list[dict[str, Any]]:
    """Extract and classify references to `feenky_repo` workflows/actions in YAML text."""
    pattern = _compile_feenky_uses_re(feenky_repo)
    latest_sha = latest_feenky_sha.strip()
    latest_tag = latest_feenky_tag.strip()
    refs: list[dict[str, Any]] = []

    for line in content.splitlines():
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        match = pattern.match(line)
        if not match:
            continue
        target, ref, raw_comment = match.group(1), match.group(2), match.group(3)
        comment = (raw_comment or "").strip()

        if _SHA40_RE.fullmatch(ref):
            if latest_sha:
                status = "up_to_date" if ref.lower() == latest_sha.lower() else "drifted"
            else:
                status = "pinned"
        elif _FLOATING_MAJOR_TAG_RE.fullmatch(ref):
            status = "floating"
        elif ref.startswith("v"):
            status = (
                ("up_to_date" if ref == latest_tag else "drifted")
                if latest_tag
                else "pinned"
            )
        else:
            status = "unpinned"

        refs.append(
            {
                "workflow_file": workflow_filename,
                "target": target,
                "ref": ref,
                "comment": comment,
                "status": status,
                "latest_sha": latest_sha,
                "latest_tag": latest_tag,
            }
        )
    return refs


def _label_names(item: dict[str, Any]) -> list[str]:
    labels: list[str] = []
    for raw in item.get("labels") or []:
        if isinstance(raw, dict):
            name = str(raw.get("name") or "").strip()
        else:
            name = str(raw or "").strip()
        if name:
            labels.append(name)
    return labels


def _tally_security_alerts(
    alerts: list[dict[str, Any]] | None,
    status: str = "ok",
) -> dict[str, Any]:
    counts = {key: 0 for key in _SEVERITY_KEYS}
    if status != "ok" or not alerts:
        return {"status": status, "count": 0, "by_severity": counts}
    total = 0
    for alert in alerts:
        if not isinstance(alert, dict):
            continue
        state = str(alert.get("state") or "open").lower()
        if state != "open":
            continue
        total += 1
        advisory = alert.get("security_advisory") or {}
        vulnerability = alert.get("security_vulnerability") or {}
        severity = (
            str(advisory.get("severity") or vulnerability.get("severity") or "").strip().lower()
        )
        if severity in counts:
            counts[severity] += 1
    return {"status": "ok", "count": total, "by_severity": counts}


def evaluate_repo_snapshot(
    repo: str,
    *,
    repo_meta: dict[str, Any] | None,
    issues_and_prs: list[dict[str, Any]] | None = None,
    security_alerts: list[dict[str, Any]] | None = None,
    security_alerts_status: str = "ok",
    workflow_refs: list[dict[str, Any]] | None = None,
    latest_tag: str | None = None,
    commits_ahead: int | None = None,
    unreleased_status: str = "ok",
    access_error: str | None = None,
) -> dict[str, Any]:
    """Build a normalized health snapshot dict for a single repository.

    Fail-closed privacy: when `repo_meta` is missing or lacks `private`, the repo
    is treated as `private=True` so public summaries redact item details.
    """
    is_private = True
    archived = False
    default_branch = ""
    if isinstance(repo_meta, dict):
        is_private = bool(repo_meta.get("private", True))
        archived = bool(repo_meta.get("archived", False))
        default_branch = str(repo_meta.get("default_branch") or "")

    needs_human: list[dict[str, Any]] = []
    proposals: list[dict[str, Any]] = []
    dependabot_prs: list[dict[str, Any]] = []

    for item in issues_and_prs or []:
        if not isinstance(item, dict):
            continue
        is_pr = "pull_request" in item and item["pull_request"] is not None
        labels = _label_names(item)
        labels_lower = {lbl.lower() for lbl in labels}
        number = item.get("number")
        title = str(item.get("title") or "").strip()
        url = str(item.get("html_url") or "")
        updated_at = str(item.get("updated_at") or "")
        created_at = str(item.get("created_at") or "")

        escalation_labels = sorted(lbl for lbl in labels if lbl.lower() in NEEDS_HUMAN_LABELS)
        if escalation_labels:
            needs_human.append(
                {
                    "number": number,
                    "kind": "pr" if is_pr else "issue",
                    "title": title,
                    "labels": escalation_labels,
                    "url": url,
                    "updated_at": updated_at,
                }
            )

        if not is_pr and "feenky:proposal" in labels_lower:
            proposals.append(
                {
                    "number": number,
                    "title": title,
                    "url": url,
                    "created_at": created_at,
                    "updated_at": updated_at,
                    "approved": "feenky:approved" in labels_lower,
                }
            )

        if is_pr:
            user = item.get("user")
            login = str(user.get("login") or "").strip().lower() if isinstance(user, dict) else ""
            if login in DEPENDABOT_LOGINS:
                dependabot_prs.append(
                    {
                        "number": number,
                        "title": title,
                        "url": url,
                        "updated_at": updated_at,
                    }
                )

    needs_human.sort(key=lambda x: x.get("number") or 0)
    proposals.sort(key=lambda x: x.get("number") or 0)
    dependabot_prs.sort(key=lambda x: x.get("number") or 0)

    alerts_summary = _tally_security_alerts(security_alerts, status=security_alerts_status)
    refs = list(workflow_refs or [])
    drifted_refs = [ref for ref in refs if ref.get("status") == "drifted"]

    if latest_tag is None and unreleased_status == "ok":
        unreleased_status = "no_tags"
    unreleased = {
        "latest_tag": latest_tag,
        "commits_ahead": commits_ahead,
        "status": unreleased_status,
    }

    if archived and not access_error:
        needs_attention = False
    else:
        needs_attention = bool(
            access_error
            or needs_human
            or proposals
            or drifted_refs
            or dependabot_prs
            or alerts_summary["count"] > 0
            or (commits_ahead or 0) > 0
        )

    return {
        "repo": repo,
        "private": is_private,
        "archived": archived,
        "default_branch": default_branch,
        "access_error": access_error,
        "needs_human": needs_human,
        "proposals": proposals,
        "dependabot_prs": dependabot_prs,
        "security_alerts": alerts_summary,
        "workflow_refs": refs,
        "drifted_refs": drifted_refs,
        "unreleased": unreleased,
        "needs_attention": needs_attention,
    }


def _short_ref(ref: str) -> str:
    if _SHA40_RE.fullmatch(ref):
        return ref[:7]
    return ref


def _format_severity_counts(by_severity: dict[str, int]) -> str:
    parts = [f"{by_severity[k]} {k}" for k in _SEVERITY_KEYS if by_severity.get(k, 0) > 0]
    return ", ".join(parts)


def _format_alert_cell(alerts: dict[str, Any]) -> str:
    status = alerts.get("status", "ok")
    if status == "ok":
        return str(alerts.get("count", 0))
    if status == "disabled":
        return "disabled"
    if status == "forbidden":
        return "n/a"
    return "error"


def _format_unreleased_cell(unreleased: dict[str, Any]) -> str:
    status = unreleased.get("status", "ok")
    tag = unreleased.get("latest_tag")
    ahead = unreleased.get("commits_ahead")
    if status == "no_tags":
        return "no tags"
    if status != "ok" or not tag or ahead is None:
        return "n/a"
    if ahead == 0:
        return f"0 ({tag})"
    return f"+{ahead} ({tag})"


def render_sns_digest(report: dict[str, Any], run_url: str = "") -> tuple[str, str]:
    """Render full plain-text (subject, message) for private AWS SNS delivery."""
    repos = report.get("repos") or []
    total = len(repos)
    attention = sum(1 for r in repos if r.get("needs_attention"))
    errors = sum(1 for r in repos if r.get("access_error"))

    if attention > 0:
        subject = f"[Feenky Fleet Patrol] Weekly digest: {attention}/{total} repo(s) need attention"
    else:
        subject = f"[Feenky Fleet Patrol] Weekly digest: all {total} repo(s) clear"
    subject = subject[:MAX_SNS_SUBJECT_CHARS]

    latest_tag = report.get("latest_feenky_tag") or "unknown"
    latest_sha = report.get("latest_feenky_sha") or ""
    latest_display = f"{latest_tag} ({latest_sha[:7]})" if latest_sha else latest_tag
    generated_at = report.get("generated_at") or ""

    lines: list[str] = [
        "Feenky Weekly Fleet Patrol Digest",
        f"Generated: {generated_at}",
        f"Latest Feenky release: {latest_display}",
        f"Summary: {total} repo(s) scanned, {attention} need attention, {errors} access error(s)",
    ]
    if run_url:
        lines.append(f"Run: {run_url}")
    lines.append("")

    for entry in repos:
        repo = entry.get("repo", "unknown")
        visibility = "private" if entry.get("private", True) else "public"
        if entry.get("archived"):
            lines.append(f"== {repo} ({visibility}, archived) ==")
            lines.append("  Skipped (archived repository).")
            lines.append("")
            continue

        lines.append(f"== {repo} ({visibility}) ==")
        if entry.get("access_error"):
            lines.append(f"  ACCESS ERROR: {entry['access_error']}")
            lines.append("")
            continue

        if not entry.get("needs_attention"):
            alerts = entry.get("security_alerts") or {}
            unreleased = entry.get("unreleased") or {}
            notes: list[str] = []
            if alerts.get("status") != "ok":
                notes.append(f"security alerts: {alerts.get('status')}")
            if unreleased.get("latest_tag"):
                notes.append(f"latest tag: {unreleased['latest_tag']}")
            suffix = f" ({'; '.join(notes)})" if notes else ""
            lines.append(f"  All clear.{suffix}")
            lines.append("")
            continue

        needs_human = entry.get("needs_human") or []
        if needs_human:
            lines.append(f"  Needs Human ({len(needs_human)}):")
            for item in needs_human:
                kind = "PR" if item.get("kind") == "pr" else "Issue"
                labels = ", ".join(item.get("labels") or [])
                lines.append(
                    f"    - #{item.get('number')} [{kind}] {item.get('title')} "
                    f"({labels}) - {item.get('url')}"
                )

        proposals = entry.get("proposals") or []
        if proposals:
            lines.append(f"  Feenky Proposals ({len(proposals)}):")
            for item in proposals:
                status_note = " [approved]" if item.get("approved") else " [awaiting approval]"
                lines.append(
                    f"    - #{item.get('number')} {item.get('title')}{status_note} - "
                    f"{item.get('url')}"
                )

        drifted = entry.get("drifted_refs") or []
        if drifted:
            lines.append(f"  Workflow Drift ({len(drifted)}):")
            for ref in drifted:
                comment_part = f" (# {ref['comment']})" if ref.get("comment") else ""
                target_ver = ref.get("latest_tag") or ""
                target_sha = (ref.get("latest_sha") or "")[:7]
                arrow_target = f"@{target_sha} ({target_ver})" if target_sha else target_ver
                lines.append(
                    f"    - {ref.get('workflow_file')}: @{_short_ref(ref.get('ref', ''))}"
                    f"{comment_part} -> {arrow_target}"
                )

        dependabot_prs = entry.get("dependabot_prs") or []
        if dependabot_prs:
            lines.append(f"  Open Dependabot PRs ({len(dependabot_prs)}):")
            for item in dependabot_prs:
                lines.append(f"    - #{item.get('number')} {item.get('title')} - {item.get('url')}")

        alerts = entry.get("security_alerts") or {}
        if alerts.get("status") == "ok" and alerts.get("count", 0) > 0:
            sev = _format_severity_counts(alerts.get("by_severity") or {})
            sev_part = f" ({sev})" if sev else ""
            lines.append(f"  Open Security Alerts: {alerts['count']}{sev_part}")
        elif alerts.get("status") in {"disabled", "forbidden", "error"}:
            lines.append(f"  Open Security Alerts: {alerts['status']}")

        unreleased = entry.get("unreleased") or {}
        ahead = unreleased.get("commits_ahead")
        tag = unreleased.get("latest_tag")
        if unreleased.get("status") == "ok" and tag and (ahead or 0) > 0:
            lines.append(f"  Unreleased Commits: {ahead} commit(s) ahead of {tag}")
        elif unreleased.get("status") == "no_tags":
            lines.append("  Unreleased Commits: no v* tags found")

        lines.append("")

    body = "\n".join(lines).rstrip() + "\n"
    if len(body) > MAX_SNS_MESSAGE_CHARS:
        suffix = "\n... (digest truncated due to SNS size limit)\n"
        body = body[: MAX_SNS_MESSAGE_CHARS - len(suffix)] + suffix
    return subject, body


def render_public_summary(
    report: dict[str, Any],
    *,
    redact_private: bool = True,
    dry_run: bool = False,
    sns_status: str = "",
) -> str:
    """Render Markdown safe for public GitHub Actions logs and step summaries.

    When `redact_private=True`, repositories with `private=True` only expose
    aggregate counts in the table — never titles, numbers, URLs, filenames, or
    raw error messages.
    """
    repos = report.get("repos") or []
    latest_tag = report.get("latest_feenky_tag") or "unknown"
    latest_sha = report.get("latest_feenky_sha") or ""
    latest_display = f"`{latest_tag}` (`{latest_sha[:7]}`)" if latest_sha else f"`{latest_tag}`"

    heading = "### Feenky Fleet Patrol [DRY RUN]" if dry_run else "### Feenky Fleet Patrol"
    lines: list[str] = [
        heading,
        "",
        f"Latest Feenky release: {latest_display}",
        "",
        "| Repo | Visibility | Status | Needs Human | Proposals | Dependabot PRs | Security Alerts | Workflow Drift | Unreleased |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- |",
    ]

    has_private = False
    for entry in repos:
        repo = entry.get("repo", "unknown")
        is_private = bool(entry.get("private", True))
        if is_private:
            has_private = True
        visibility = "private" if is_private else "public"

        if entry.get("archived"):
            lines.append(f"| `{repo}` | {visibility} | archived | 0 | 0 | 0 | - | 0 | - |")
            continue

        if entry.get("access_error"):
            lines.append(f"| `{repo}` | {visibility} | error | - | - | - | - | - | - |")
            continue

        status = "attention" if entry.get("needs_attention") else "clear"
        nh_count = len(entry.get("needs_human") or [])
        prop_count = len(entry.get("proposals") or [])
        dep_count = len(entry.get("dependabot_prs") or [])
        alert_cell = _format_alert_cell(entry.get("security_alerts") or {})
        drift_count = len(entry.get("drifted_refs") or [])
        unrel_cell = _format_unreleased_cell(entry.get("unreleased") or {})
        lines.append(
            f"| `{repo}` | {visibility} | {status} | {nh_count} | {prop_count} | "
            f"{dep_count} | {alert_cell} | {drift_count} | {unrel_cell} |"
        )

    if redact_private and has_private:
        lines.extend(
            [
                "",
                "_Private repository titles and item details are redacted from public logs; "
                "full details are delivered via AWS SNS._",
            ]
        )

    detail_sections: list[str] = []
    for entry in repos:
        if entry.get("archived"):
            continue
        is_private = bool(entry.get("private", True))
        if redact_private and is_private:
            continue
        if not entry.get("needs_attention"):
            continue

        repo = entry.get("repo", "unknown")
        bullets: list[str] = []
        if entry.get("access_error"):
            bullets.append(f"- Access error: `{entry['access_error']}`")
        for item in entry.get("needs_human") or []:
            kind = "PR" if item.get("kind") == "pr" else "Issue"
            labels = ", ".join(item.get("labels") or [])
            bullets.append(
                f"- Needs human ({kind}): [#{item.get('number')} {item.get('title')}]"
                f"({item.get('url')}) (`{labels}`)"
            )
        for item in entry.get("proposals") or []:
            state = "approved" if item.get("approved") else "awaiting approval"
            bullets.append(
                f"- Proposal ({state}): [#{item.get('number')} {item.get('title')}]"
                f"({item.get('url')})"
            )
        for ref in entry.get("drifted_refs") or []:
            comment_part = f" (`# {ref['comment']}`)" if ref.get("comment") else ""
            target_tag = ref.get("latest_tag") or ""
            target_sha = (ref.get("latest_sha") or "")[:7]
            bullets.append(
                f"- Workflow drift: `{ref.get('workflow_file')}` at "
                f"`{_short_ref(ref.get('ref', ''))}`{comment_part} -> "
                f"`{target_sha}` (`{target_tag}`)"
            )
        for item in entry.get("dependabot_prs") or []:
            bullets.append(
                f"- Dependabot PR: [#{item.get('number')} {item.get('title')}]({item.get('url')})"
            )
        alerts = entry.get("security_alerts") or {}
        if alerts.get("status") == "ok" and alerts.get("count", 0) > 0:
            sev = _format_severity_counts(alerts.get("by_severity") or {})
            sev_part = f" ({sev})" if sev else ""
            bullets.append(f"- Security alerts: {alerts['count']}{sev_part}")
        unreleased = entry.get("unreleased") or {}
        if (
            unreleased.get("status") == "ok"
            and unreleased.get("latest_tag")
            and (unreleased.get("commits_ahead") or 0) > 0
        ):
            bullets.append(
                f"- Unreleased commits: `{unreleased['commits_ahead']}` ahead of "
                f"`{unreleased['latest_tag']}`"
            )
        if bullets:
            detail_sections.append(f"#### `{repo}`\n\n" + "\n".join(bullets))

    if detail_sections:
        lines.extend(["", *detail_sections])

    if sns_status:
        lines.extend(["", f"SNS delivery: {sns_status}"])

    return "\n".join(lines) + "\n"


class GitHubAPIError(Exception):
    """Lightweight exception carrying HTTP status and sanitized message."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class GitHubClient:
    """Minimal stdlib GitHub REST API client."""

    def __init__(self, token: str = "", api_base: str = "https://api.github.com") -> None:
        self.token = token.strip()
        self.api_base = api_base.rstrip("/")

    def get_json(self, path: str) -> Any:
        url = f"{self.api_base}{path}"
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "feenky-fleet-patrol",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            body_text = ""
            try:
                raw_body = exc.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw_body)
                if isinstance(parsed, dict):
                    body_text = str(parsed.get("message") or "")
            except Exception:
                body_text = ""
            raise GitHubAPIError(exc.code, body_text or f"HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise GitHubAPIError(0, f"network error: {exc.reason}") from exc

    def list_open_issues_and_prs(self, repo: str, max_pages: int = MAX_ISSUE_PAGES) -> list[dict]:
        items: list[dict[str, Any]] = []
        for page in range(1, max_pages + 1):
            batch = self.get_json(f"/repos/{repo}/issues?state=open&per_page=100&page={page}")
            if not isinstance(batch, list) or not batch:
                break
            items.extend(batch)
            if len(batch) < 100:
                break
        return items

    def list_workflow_contents(self, repo: str) -> dict[str, str]:
        try:
            entries = self.get_json(f"/repos/{repo}/contents/.github/workflows")
        except GitHubAPIError as exc:
            if exc.status == 404:
                return {}
            raise
        if not isinstance(entries, list):
            return {}
        contents: dict[str, str] = {}
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("type") != "file":
                continue
            name = str(entry.get("name") or "")
            if not name.endswith((".yml", ".yaml")):
                continue
            file_data = self.get_json(
                f"/repos/{repo}/contents/.github/workflows/{urllib.parse.quote(name)}"
            )
            if not isinstance(file_data, dict):
                continue
            encoded = str(file_data.get("content") or "")
            if not encoded:
                continue
            try:
                contents[name] = base64.b64decode(encoded).decode("utf-8", errors="replace")
            except Exception:
                continue
        return contents


def collect_fleet_report(
    client: GitHubClient,
    repos: list[str],
    feenky_repo: str = DEFAULT_FEENKY_REPO,
) -> dict[str, Any]:
    """Query GitHub API for `repos` and return a structured Fleet Patrol report."""
    latest_feenky_tag = ""
    latest_feenky_sha = ""
    try:
        feenky_tags = client.get_json(f"/repos/{feenky_repo}/tags?per_page=30")
        if isinstance(feenky_tags, list):
            tag, sha = select_latest_semver_tag(feenky_tags)
            latest_feenky_tag = tag or ""
            latest_feenky_sha = sha or ""
    except GitHubAPIError:
        pass

    repo_snapshots: list[dict[str, Any]] = []
    for repo in repos:
        try:
            meta = client.get_json(f"/repos/{repo}")
        except GitHubAPIError as exc:
            if exc.status in {403, 404}:
                err = f"HTTP {exc.status} (not found or App not installed)"
            elif exc.status > 0:
                err = f"HTTP {exc.status}"
            else:
                err = exc.message
            repo_snapshots.append(evaluate_repo_snapshot(repo, repo_meta=None, access_error=err))
            continue

        if isinstance(meta, dict) and meta.get("archived"):
            repo_snapshots.append(evaluate_repo_snapshot(repo, repo_meta=meta))
            continue

        default_branch = str((meta or {}).get("default_branch") or "main")

        try:
            issues_and_prs = client.list_open_issues_and_prs(repo)
        except GitHubAPIError as exc:
            err = f"HTTP {exc.status} while listing issues/PRs" if exc.status else exc.message
            repo_snapshots.append(evaluate_repo_snapshot(repo, repo_meta=meta, access_error=err))
            continue

        security_alerts: list[dict[str, Any]] = []
        security_alerts_status = "ok"
        try:
            alerts_payload = client.get_json(
                f"/repos/{repo}/dependabot/alerts?state=open&per_page=100"
            )
            if isinstance(alerts_payload, list):
                security_alerts = alerts_payload
        except GitHubAPIError as exc:
            if exc.status == 403 and "disabled" in exc.message.lower():
                security_alerts_status = "disabled"
            elif exc.status in {403, 404}:
                security_alerts_status = "forbidden"
            else:
                security_alerts_status = "error"

        workflow_refs: list[dict[str, Any]] = []
        try:
            wf_files = client.list_workflow_contents(repo)
            for wf_name, wf_text in sorted(wf_files.items()):
                workflow_refs.extend(
                    extract_feenky_workflow_refs(
                        wf_name,
                        wf_text,
                        feenky_repo=feenky_repo,
                        latest_feenky_sha=latest_feenky_sha,
                        latest_feenky_tag=latest_feenky_tag,
                    )
                )
        except GitHubAPIError:
            workflow_refs = []

        latest_tag: str | None = None
        commits_ahead: int | None = None
        unreleased_status = "ok"
        try:
            tags = client.get_json(f"/repos/{repo}/tags?per_page=30")
            if isinstance(tags, list):
                latest_tag, _ = select_latest_semver_tag(tags)
            if latest_tag is None:
                unreleased_status = "no_tags"
            else:
                compare_ref = urllib.parse.quote(latest_tag, safe="")
                head_ref = urllib.parse.quote(default_branch, safe="")
                compare = client.get_json(f"/repos/{repo}/compare/{compare_ref}...{head_ref}")
                if isinstance(compare, dict) and isinstance(compare.get("ahead_by"), int):
                    commits_ahead = compare["ahead_by"]
                else:
                    unreleased_status = "error"
        except GitHubAPIError:
            unreleased_status = "error"

        repo_snapshots.append(
            evaluate_repo_snapshot(
                repo,
                repo_meta=meta,
                issues_and_prs=issues_and_prs,
                security_alerts=security_alerts,
                security_alerts_status=security_alerts_status,
                workflow_refs=workflow_refs,
                latest_tag=latest_tag,
                commits_ahead=commits_ahead,
                unreleased_status=unreleased_status,
            )
        )

    generated_at = dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "generated_at": generated_at,
        "feenky_repo": feenky_repo,
        "latest_feenky_tag": latest_feenky_tag,
        "latest_feenky_sha": latest_feenky_sha,
        "repos": repo_snapshots,
    }


def _write_text(path_str: str, content: str) -> None:
    path = Path(path_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _write_github_output(path_str: str, values: dict[str, Any]) -> None:
    path = Path(path_str)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        for key, value in values.items():
            fh.write(f"{key}={value}\n")


def _cmd_collect(args: argparse.Namespace) -> int:
    repos = parse_repos(args.repos)
    if not repos:
        raise ValueError("No repositories specified for Fleet Patrol")

    token = os.environ.get(args.token_env, "")
    client = GitHubClient(token=token)
    report = collect_fleet_report(client, repos=repos, feenky_repo=args.feenky_repo)

    dry_run = parse_bool(args.dry_run, default=False)
    send_when_clean = parse_bool(args.send_when_clean, default=True)
    entries = report.get("repos") or []
    repos_scanned = len(entries)
    attention_count = sum(1 for r in entries if r.get("needs_attention"))
    repos_with_errors = sum(1 for r in entries if r.get("access_error"))
    has_attention = attention_count > 0
    should_notify = (not dry_run) and (has_attention or send_when_clean)

    subject, sns_body = render_sns_digest(report, run_url=args.run_url)
    public_summary = render_public_summary(
        report,
        redact_private=args.redact_private,
        dry_run=dry_run,
    )

    if args.json_out:
        _write_text(args.json_out, json.dumps(report, indent=2) + "\n")
    if args.sns_subject_file:
        _write_text(args.sns_subject_file, subject + "\n")
    if args.sns_message_file:
        _write_text(args.sns_message_file, sns_body)
    if args.public_summary_file:
        _write_text(args.public_summary_file, public_summary)
    if args.github_output:
        _write_github_output(
            args.github_output,
            {
                "repos_scanned": repos_scanned,
                "attention_count": attention_count,
                "repos_with_errors": repos_with_errors,
                "has_attention": str(has_attention).lower(),
                "should_notify": str(should_notify).lower(),
                "latest_feenky_tag": report.get("latest_feenky_tag") or "",
                "latest_feenky_sha": report.get("latest_feenky_sha") or "",
            },
        )

    print(
        f"Fleet Patrol collected {repos_scanned} repo(s): "
        f"{attention_count} need attention, {repos_with_errors} error(s), "
        f"should_notify={str(should_notify).lower()}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Feenky Fleet Patrol collector & renderer")
    subparsers = parser.add_subparsers(dest="command", required=True)

    collect = subparsers.add_parser("collect", help="Collect fleet health and render digests")
    collect.add_argument(
        "--repos",
        default=",".join(DEFAULT_FLEET_REPOS),
        help="Comma/whitespace-separated list of owner/repo targets",
    )
    collect.add_argument(
        "--feenky-repo",
        default=DEFAULT_FEENKY_REPO,
        help="Canonical Feenky repository for SHA drift checks",
    )
    collect.add_argument(
        "--token-env",
        default="GH_TOKEN",
        help="Environment variable holding the GitHub API token",
    )
    collect.add_argument(
        "--redact-private",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Redact private repo titles/URLs/details from public summary (default: true)",
    )
    collect.add_argument(
        "--dry-run",
        default="false",
        help="'true' or 'false' (default: false)",
    )
    collect.add_argument(
        "--send-when-clean",
        default="true",
        help="'true' or 'false' (default: true)",
    )
    collect.add_argument(
        "--run-url",
        default="",
        help="Optional GitHub Actions run URL for SNS digest",
    )
    collect.add_argument("--json-out", default="", help="Optional path for full JSON report")
    collect.add_argument("--sns-subject-file", default="", help="Optional path for SNS subject")
    collect.add_argument("--sns-message-file", default="", help="Optional path for SNS message")
    collect.add_argument(
        "--public-summary-file",
        default="",
        help="Optional path for redacted public Markdown summary",
    )
    collect.add_argument("--github-output", default="", help="Optional GITHUB_OUTPUT file path")
    collect.set_defaults(func=_cmd_collect)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
