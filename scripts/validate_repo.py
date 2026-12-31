#!/usr/bin/env python3
"""Validate workflow/action YAML, JSON schemas, bash syntax, and run-agy extractor."""

from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
_SHA40_RE = re.compile(r"^[0-9a-fA-F]{40}$")
_SELF_ACTION_PREFIX = "mhoofman/feenky/"


def _load_yaml(path: Path) -> Any:
    import yaml

    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def validate_yaml_and_bash() -> None:
    workflow_files = sorted(glob.glob(str(REPO_ROOT / ".github/workflows/*.yml")))
    yaml_files = sorted([
        *workflow_files,
        str(REPO_ROOT / ".github/dependabot.yml"),
        str(REPO_ROOT / "actions/run-agy/action.yml"),
    ])

    for path_str in yaml_files:
        path = Path(path_str)
        rel = path.relative_to(REPO_ROOT)
        data = _load_yaml(path)
        print(f"OK YAML: {rel}")

        if str(rel).startswith(".github/workflows/"):
            for job_name, job in (data.get("jobs") or {}).items():
                for step in job.get("steps") or []:
                    _check_bash_step(step, f"{rel} / {job_name} / {step.get('name')}")
        elif str(rel) == "actions/run-agy/action.yml":
            for step in data.get("runs", {}).get("steps") or []:
                _check_bash_step(step, f"{rel} / {step.get('name')}")


def _check_bash_step(step: dict[str, Any], label: str) -> None:
    script = step.get("run")
    if not script:
        return
    res = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True)
    if res.returncode != 0:
        sys.exit(f"bash -n failed: {label}\n{res.stderr}")
    print(f"OK bash -n: {label}")


def check_action_ref(uses: Any) -> str | None:
    """Return an error reason if `uses` is not an allowed or 40-char SHA-pinned reference."""
    if not isinstance(uses, str) or not uses.strip():
        return "empty or non-string uses reference"

    ref_str = uses.strip()
    if ref_str.startswith("./"):
        parts = ref_str[2:].split("/")
        if len(ref_str) <= 2 or not any(parts) or ".." in parts:
            return f"invalid local action reference {ref_str!r}"
        return None

    if ref_str.startswith(_SELF_ACTION_PREFIX):
        path_part = ref_str.partition("@")[0]
        if ".." in path_part.split("/"):
            return f"invalid self-reference {ref_str!r}"
        return None

    target, sep, ref = ref_str.partition("@")
    target_parts = target.split("/")
    if not sep or not ref or len(target_parts) < 2 or not all(target_parts):
        return f"unpinned action reference {ref_str!r} (expected owner/repo@<40-char-sha>)"

    if not _SHA40_RE.fullmatch(ref):
        return (
            f"third-party action reference {ref_str!r} must be pinned to a "
            "40-character hex commit SHA"
        )
    return None


def find_unpinned_actions(data: Any, label: str = "<input>") -> list[str]:
    """Inspect a parsed workflow or composite action dict for unpinned `uses:` entries."""
    if not isinstance(data, dict):
        return []

    violations: list[str] = []

    jobs = data.get("jobs")
    if isinstance(jobs, dict):
        for job_id, job in jobs.items():
            if not isinstance(job, dict):
                continue
            job_uses = job.get("uses")
            if job_uses is not None:
                err = check_action_ref(job_uses)
                if err:
                    violations.append(f"{label} / {job_id}: {err}")
            steps = job.get("steps")
            if isinstance(steps, list):
                for idx, step in enumerate(steps, start=1):
                    if not isinstance(step, dict) or step.get("uses") is None:
                        continue
                    err = check_action_ref(step.get("uses"))
                    if err:
                        step_label = step.get("name") or step.get("id") or f"step #{idx}"
                        violations.append(f"{label} / {job_id} / {step_label}: {err}")

    runs = data.get("runs")
    if isinstance(runs, dict):
        steps = runs.get("steps")
        if isinstance(steps, list):
            for idx, step in enumerate(steps, start=1):
                if not isinstance(step, dict) or step.get("uses") is None:
                    continue
                err = check_action_ref(step.get("uses"))
                if err:
                    step_label = step.get("name") or step.get("id") or f"step #{idx}"
                    violations.append(f"{label} / {step_label}: {err}")

    return violations


def validate_action_pinning(repo_root: Path = REPO_ROOT) -> None:
    workflow_files = sorted(glob.glob(str(repo_root / ".github/workflows/*.yml")))
    action_files = sorted(glob.glob(str(repo_root / "actions/*/action.yml")))

    violations: list[str] = []
    for path_str in [*workflow_files, *action_files]:
        path = Path(path_str)
        rel = path.relative_to(repo_root)
        data = _load_yaml(path)
        file_violations = find_unpinned_actions(data, str(rel))
        if file_violations:
            violations.extend(file_violations)
        else:
            print(f"OK pinning: {rel}")

    if violations:
        sys.exit("Action pinning check failed:\n" + "\n".join(f"- {v}" for v in violations))


def find_non_executable_shebang_scripts(
    staged_entries: list[tuple[str, str]],
    repo_root: Path = REPO_ROOT,
) -> list[str]:
    """Return violations for `.py` files with a shebang that are not mode `100755` in git."""
    violations: list[str] = []
    for mode, rel_path in staged_entries:
        if not rel_path.endswith(".py"):
            continue
        file_path = repo_root / rel_path
        if not file_path.is_file():
            continue
        with file_path.open("rb") as fh:
            prefix = fh.read(2)
        if prefix == b"#!" and mode != "100755":
            violations.append(f"{rel_path} (git index mode {mode}, expected 100755)")
    return violations


def validate_script_executables(repo_root: Path = REPO_ROOT) -> None:
    res = subprocess.run(
        ["git", "-C", str(repo_root), "ls-files", "--stage", "scripts/"],
        text=True,
        capture_output=True,
    )
    if res.returncode != 0:
        return

    staged_entries: list[tuple[str, str]] = []
    for line in res.stdout.splitlines():
        if "\t" not in line:
            continue
        meta, rel_path = line.split("\t", 1)
        parts = meta.split()
        if parts:
            staged_entries.append((parts[0], rel_path))

    violations = find_non_executable_shebang_scripts(staged_entries, repo_root)
    if violations:
        bad_paths = " ".join(v.split(" ", 1)[0] for v in violations)
        sys.exit(
            "Script executable mode check failed (ruff EXE001 guard):\n"
            + "\n".join(f"- {v}" for v in violations)
            + f"\nFix with: git update-index --chmod=+x {bad_paths}"
        )
    print("OK script modes: scripts/")


def validate_json_schemas() -> None:
    schema_files = [
        str(Path(p).relative_to(REPO_ROOT))
        for p in sorted(glob.glob(str(REPO_ROOT / "schemas/*.json")))
    ]
    json_files = (
        *schema_files,
        "release-please-config.json",
        ".release-please-manifest.json",
    )
    for rel in json_files:
        json_path = REPO_ROOT / rel
        with json_path.open("r", encoding="utf-8") as fh:
            json.load(fh)
        print(f"OK JSON: {rel}")


def smoke_test_run_agy_extractor() -> None:
    action_path = REPO_ROOT / "actions/run-agy/action.yml"
    action = _load_yaml(action_path)

    run_script = action["runs"]["steps"][1]["run"]
    match = re.search(r'STRUCTURED="\$\(python3.*?\n\s*\)"', run_script, re.DOTALL)
    if not match:
        sys.exit("Extractor block not found in actions/run-agy/action.yml")
    block = match.group(0)

    cases = {
        "structured_output": (
            {"structured_output": {"verdict": "SAFE_TO_MERGE", "release_impact": "none"}},
            '{"verdict":"SAFE_TO_MERGE","release_impact":"none"}',
        ),
        "raw_response": (
            {"response": '{"verdict": "NEEDS_HUMAN", "release_impact": "patch"}'},
            '{"verdict":"NEEDS_HUMAN","release_impact":"patch"}',
        ),
        "fenced_response": (
            {
                "response": (
                    'Here you go:\n```json\n{"verdict": "SAFE_TO_MERGE", "release_impact": "patch"}\n```\nDone.'
                )
            },
            '{"verdict":"SAFE_TO_MERGE","release_impact":"patch"}',
        ),
    }

    with tempfile.TemporaryDirectory() as tmpdir:
        for name, (payload, expected) in cases.items():
            result_path = os.path.join(tmpdir, f"{name}.json")
            with open(result_path, "w", encoding="utf-8") as fh:
                json.dump(payload, fh)
            script = f'RESULT_FILE="{result_path}"\n{block}\nprintf "%s" "$STRUCTURED"\n'
            res = subprocess.run(
                ["bash", "-euo", "pipefail", "-c", script],
                text=True,
                capture_output=True,
            )
            if res.returncode != 0:
                sys.exit(f"extractor bash failed for {name}: {res.stderr}")
            if res.stdout != expected:
                sys.exit(f"{name}: got {res.stdout!r}, expected {expected!r}")
            print(f"OK extractor:{name}")


def smoke_test_run_agy_stream_parser() -> None:
    action_path = REPO_ROOT / "actions/run-agy/action.yml"
    action = _load_yaml(action_path)

    run_script = action["runs"]["steps"][1]["run"]
    match = re.search(
        r"agy \"\$\{args\[@\]\}\".*?python3 -u -c '\n(.*?)\n'\s+\"\$RESULT_FILE\"",
        run_script,
        re.DOTALL,
    )
    if not match:
        sys.exit("stream-json parser block not found in actions/run-agy/action.yml")
    parser_code = match.group(1)

    events = [
        {
            "event": "init",
            "init": {"model": "gemini-4-hydrogen", "permission_mode": "request-review"},
        },
        {
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "step_type": "tool",
                "state": "ACTIVE",
                "tool_name": "read_file",
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "step_type": "tool",
                "state": "ACTIVE",
                "tool_name": "read_file",
            },
        },
        {
            "event": "step_update",
            "step_update": {
                "step_index": 1,
                "step_type": "tool",
                "state": "DONE",
                "tool_name": "read_file",
                "duration_seconds": 0.4,
                "usage": {"total_tokens": 123},
            },
        },
        {
            "event": "result",
            "result": {"status": "SUCCESS", "num_turns": 1, "duration_seconds": 2.5},
        },
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        result_path = Path(tmpdir) / "stream-result.json"
        ndjson = "\n".join(json.dumps(e) for e in events) + "\nnot-json-line\n"
        res = subprocess.run(
            ["python3", "-u", "-c", parser_code, str(result_path)],
            input=ndjson,
            text=True,
            capture_output=True,
        )
        if res.returncode != 0:
            sys.exit(f"stream-json parser failed: {res.stderr}")
        if not result_path.is_file():
            sys.exit("stream-json parser did not write RESULT_FILE")
        saved = json.loads(result_path.read_text(encoding="utf-8"))
        if saved.get("status") != "SUCCESS" or saved.get("num_turns") != 1:
            sys.exit(f"stream-json parser wrote unexpected result: {saved!r}")
        if res.stdout.count("[agy] step #1 tool tool=read_file ACTIVE") != 1:
            sys.exit(f"stream-json parser did not deduplicate ACTIVE step:\n{res.stdout}")
        for expected in (
            "[agy] init model=gemini-4-hydrogen permission_mode=request-review",
            "[agy] step #1 tool tool=read_file DONE (0.4s) tokens=123",
            "[agy] result status=SUCCESS turns=1 duration=2.5s",
            "[agy] not-json-line",
        ):
            if expected not in res.stdout:
                sys.exit(f"stream-json parser missing {expected!r} in:\n{res.stdout}")
        print("OK stream_parser:events")

        fallback_path = Path(tmpdir) / "fallback-result.json"
        fallback_in = json.dumps({"status": "ERROR", "error": "boom"}) + "\n"
        res_fb = subprocess.run(
            ["python3", "-u", "-c", parser_code, str(fallback_path)],
            input=fallback_in,
            text=True,
            capture_output=True,
        )
        if res_fb.returncode != 0:
            sys.exit(f"stream-json parser fallback failed: {res_fb.stderr}")
        saved_fb = json.loads(fallback_path.read_text(encoding="utf-8"))
        if saved_fb.get("status") != "ERROR" or saved_fb.get("error") != "boom":
            sys.exit(f"stream-json parser fallback wrote unexpected result: {saved_fb!r}")
        print("OK stream_parser:fallback")


def main() -> int:
    validate_yaml_and_bash()
    validate_action_pinning()
    validate_script_executables()
    validate_json_schemas()
    smoke_test_run_agy_extractor()
    smoke_test_run_agy_stream_parser()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
