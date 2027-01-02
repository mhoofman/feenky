import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import validate_repo  # noqa: E402

HAS_YAML = importlib.util.find_spec("yaml") is not None


class TestValidateRepoPinning(unittest.TestCase):
    def test_check_action_ref_allows_valid_40_char_sha(self) -> None:
        sha_lower = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        sha_upper = sha_lower.upper()
        self.assertIsNone(validate_repo.check_action_ref(f"actions/checkout@{sha_lower}"))
        self.assertIsNone(validate_repo.check_action_ref(f"actions/checkout@{sha_upper}"))
        self.assertIsNone(
            validate_repo.check_action_ref(f"github/codeql-action/init@{sha_lower}")
        )

    def test_check_action_ref_allows_local_and_self_references(self) -> None:
        self.assertIsNone(validate_repo.check_action_ref("./actions/run-agy"))
        self.assertIsNone(validate_repo.check_action_ref("./.github/workflows/ci.yml"))
        self.assertIsNone(
            validate_repo.check_action_ref("mhoofman/feenky/actions/run-agy@v1")
        )
        self.assertIsNone(
            validate_repo.check_action_ref(
                "mhoofman/feenky/.github/workflows/scout-agent.yml@v1"
            )
        )

    def test_check_action_ref_rejects_unpinned_and_malformed_refs(self) -> None:
        bad_refs = [
            "actions/checkout@v4",
            "actions/checkout@main",
            "actions/checkout@3d3c42e",
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b",
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1a",
            "actions/checkout@zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",
            "actions/checkout",
            "checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
            "./../other/action",
            "mhoofman/feenky/../other/action@v1",
            "",
            None,
        ]
        for ref in bad_refs:
            with self.subTest(ref=ref):
                self.assertIsNotNone(validate_repo.check_action_ref(ref))

    def test_find_unpinned_actions_inspects_workflows_and_composite_actions(self) -> None:
        valid_sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        workflow = {
            "jobs": {
                "reusable_ok": {
                    "uses": "mhoofman/feenky/.github/workflows/scout-agent.yml@v1",
                },
                "reusable_bad": {
                    "uses": "third-party/repo/.github/workflows/ci.yml@v2",
                },
                "build": {
                    "steps": [
                        {"name": "Checkout", "uses": f"actions/checkout@{valid_sha}"},
                        {"name": "Local", "uses": "./actions/run-agy"},
                        {"name": "Bad step", "uses": "actions/setup-python@v5"},
                    ]
                },
            }
        }
        violations = validate_repo.find_unpinned_actions(workflow, ".github/workflows/test.yml")
        self.assertEqual(len(violations), 2)
        self.assertIn(".github/workflows/test.yml / reusable_bad", violations[0])
        self.assertIn("third-party/repo/.github/workflows/ci.yml@v2", violations[0])
        self.assertIn(".github/workflows/test.yml / build / Bad step", violations[1])
        self.assertIn("actions/setup-python@v5", violations[1])

        composite = {
            "runs": {
                "using": "composite",
                "steps": [
                    {"name": "Run agy", "uses": "mhoofman/feenky/actions/run-agy@v1"},
                    {"uses": "actions/cache@v4"},
                ],
            }
        }
        action_violations = validate_repo.find_unpinned_actions(
            composite, "actions/demo/action.yml"
        )
        self.assertEqual(len(action_violations), 1)
        self.assertIn("actions/demo/action.yml / step #2", action_violations[0])
        self.assertIn("actions/cache@v4", action_violations[0])

    @unittest.skipUnless(HAS_YAML, "PyYAML is required to test validate_action_pinning()")
    def test_validate_action_pinning_on_disk_files(self) -> None:
        valid_sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            wf_dir = root / ".github/workflows"
            act_dir = root / "actions/demo"
            wf_dir.mkdir(parents=True)
            act_dir.mkdir(parents=True)

            (wf_dir / "ok.yml").write_text(
                f"jobs:\n  test:\n    steps:\n      - uses: actions/checkout@{valid_sha}\n",
                encoding="utf-8",
            )
            (act_dir / "action.yml").write_text(
                "runs:\n  using: composite\n  steps:\n    - uses: ./actions/run-agy\n",
                encoding="utf-8",
            )
            validate_repo.validate_action_pinning(root)

            (wf_dir / "bad.yml").write_text(
                "jobs:\n  test:\n    uses: some-org/some-repo/.github/workflows/ci.yml@v1\n",
                encoding="utf-8",
            )
            with self.assertRaises(SystemExit) as ctx:
                validate_repo.validate_action_pinning(root)
            self.assertIn(".github/workflows/bad.yml / test", str(ctx.exception))


class TestValidateRepoScriptModes(unittest.TestCase):
    def test_find_non_executable_shebang_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            scripts_dir = root / "scripts"
            scripts_dir.mkdir()
            (scripts_dir / "exec_ok.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            (scripts_dir / "exec_bad.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            (scripts_dir / "lib.py").write_text("print('no shebang')\n", encoding="utf-8")

            entries = [
                ("100755", "scripts/exec_ok.py"),
                ("100644", "scripts/exec_bad.py"),
                ("100644", "scripts/lib.py"),
                ("100644", "scripts/missing.py"),
            ]
            violations = validate_repo.find_non_executable_shebang_scripts(entries, root)
            self.assertEqual(
                violations,
                ["scripts/exec_bad.py (git index mode 100644, expected 100755)"],
            )

    def test_validate_script_executables_detects_non_exec_with_filemode_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            scripts_dir = root / "scripts"
            scripts_dir.mkdir()
            script = scripts_dir / "tool.py"
            script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")

            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(
                ["git", "-C", str(root), "config", "core.filemode", "false"],
                check=True,
            )
            subprocess.run(["git", "-C", str(root), "add", "scripts/tool.py"], check=True)

            with self.assertRaises(SystemExit) as ctx:
                validate_repo.validate_script_executables(root)
            msg = str(ctx.exception)
            self.assertIn("scripts/tool.py", msg)
            self.assertIn("git update-index --chmod=+x scripts/tool.py", msg)

            subprocess.run(
                ["git", "-C", str(root), "update-index", "--chmod=+x", "scripts/tool.py"],
                check=True,
            )
            validate_repo.validate_script_executables(root)


@unittest.skipUnless(HAS_YAML, "PyYAML is required to inspect workflow YAML")
class TestDryRunResolution(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parent.parent.parent

    def _load_step(self, rel_path: str, job_name: str, step_id: str) -> dict:
        import yaml

        workflow_path = self.REPO_ROOT / rel_path
        with workflow_path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)
        for step in data["jobs"][job_name]["steps"]:
            if step.get("id") == step_id:
                return step
        self.fail(f"Step {step_id!r} not found in {rel_path} / {job_name}")

    def _run_dry_run_block(self, run_script: str, env_vars: dict[str, str]) -> str:
        match = re.search(
            r'^DRY_RUN=.*\n\[\[ -z "\$DRY_RUN" \]\] && DRY_RUN="true"$',
            run_script,
            re.MULTILINE,
        )
        self.assertIsNotNone(match, "Could not find DRY_RUN resolution block")
        block = match.group(0)
        script = f'{block}\nprintf "%s" "$DRY_RUN"\n'
        proc_env = {**os.environ, **env_vars}
        res = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", script],
            env=proc_env,
            text=True,
            capture_output=True,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return res.stdout

    def test_dependabot_agent_dry_run_resolution(self) -> None:
        rel_path = ".github/workflows/dependabot-agent.yml"
        raw_text = (self.REPO_ROOT / rel_path).read_text(encoding="utf-8")
        self.assertNotIn("AGENT_DRY_RUN", raw_text)

        step = self._load_step(rel_path, "agent", "resolve")
        env = step["env"]
        self.assertEqual(env.get("VAR_DRY_RUN"), "${{ vars.DEPENDABOT_DRY_RUN || 'true' }}")

        run_script = step["run"]

        # 1. Explicit input overrides repo variable
        self.assertEqual(
            self._run_dry_run_block(
                run_script,
                {"INPUT_DRY_RUN": "false", "VAR_DRY_RUN": "true"},
            ),
            "false",
        )

        # 2. DEPENDABOT_DRY_RUN applies when input is blank
        self.assertEqual(
            self._run_dry_run_block(
                run_script,
                {"INPUT_DRY_RUN": "", "VAR_DRY_RUN": "false"},
            ),
            "false",
        )

        # 3. Default when both are empty is 'true'
        self.assertEqual(
            self._run_dry_run_block(
                run_script,
                {"INPUT_DRY_RUN": "", "VAR_DRY_RUN": ""},
            ),
            "true",
        )

    def test_ci_autofix_agent_dry_run_resolution(self) -> None:
        rel_path = ".github/workflows/ci-autofix-agent.yml"
        raw_text = (self.REPO_ROOT / rel_path).read_text(encoding="utf-8")
        self.assertNotIn("AGENT_DRY_RUN", raw_text)

        step = self._load_step(rel_path, "feenky-ci-autofix", "preflight")
        env = step["env"]
        self.assertEqual(
            env.get("VAR_CI_AUTOFIX_DRY_RUN"), "${{ vars.CI_AUTOFIX_DRY_RUN || '' }}"
        )
        self.assertEqual(
            env.get("VAR_DEPENDABOT_DRY_RUN"), "${{ vars.DEPENDABOT_DRY_RUN || 'true' }}"
        )

        run_script = step["run"]

        # 1. Explicit input overrides all vars
        self.assertEqual(
            self._run_dry_run_block(
                run_script,
                {
                    "INPUT_DRY_RUN": "false",
                    "VAR_CI_AUTOFIX_DRY_RUN": "true",
                    "VAR_DEPENDABOT_DRY_RUN": "true",
                },
            ),
            "false",
        )

        # 2. CI_AUTOFIX_DRY_RUN overrides DEPENDABOT_DRY_RUN
        self.assertEqual(
            self._run_dry_run_block(
                run_script,
                {
                    "INPUT_DRY_RUN": "",
                    "VAR_CI_AUTOFIX_DRY_RUN": "false",
                    "VAR_DEPENDABOT_DRY_RUN": "true",
                },
            ),
            "false",
        )

        # 3. DEPENDABOT_DRY_RUN applies when input and CI_AUTOFIX_DRY_RUN are blank
        self.assertEqual(
            self._run_dry_run_block(
                run_script,
                {
                    "INPUT_DRY_RUN": "",
                    "VAR_CI_AUTOFIX_DRY_RUN": "",
                    "VAR_DEPENDABOT_DRY_RUN": "false",
                },
            ),
            "false",
        )

        # 4. Default when all are empty is 'true'
        self.assertEqual(
            self._run_dry_run_block(
                run_script,
                {
                    "INPUT_DRY_RUN": "",
                    "VAR_CI_AUTOFIX_DRY_RUN": "",
                    "VAR_DEPENDABOT_DRY_RUN": "",
                },
            ),
            "true",
        )


@unittest.skipUnless(HAS_YAML, "PyYAML is required to inspect workflow YAML")
class TestPrReviewAppTokenDeferral(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parent.parent.parent

    def test_pr_review_defers_app_token_until_after_preflight_and_dry_run(self) -> None:
        import yaml

        workflow_path = self.REPO_ROOT / ".github/workflows/pr-review-agent.yml"
        with workflow_path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)

        steps = data["jobs"]["feenky-pr-review"]["steps"]
        by_id = {step["id"]: (idx, step) for idx, step in enumerate(steps) if "id" in step}
        by_name = {step["name"]: (idx, step) for idx, step in enumerate(steps) if "name" in step}

        preflight_idx, preflight = by_id["preflight"]
        agy_review_idx, _ = by_id["agy_review"]
        app_token_idx, app_token = by_id["app_token"]
        publish_idx, publish = by_name["Validate and publish advisory PR review"]

        # Preflight must use github.token and not depend on app_token.
        self.assertEqual(preflight["env"].get("GH_TOKEN"), "${{ github.token }}")
        self.assertNotIn("app_token", str(preflight))

        # Ordering: preflight -> agy_review -> app_token -> publish.
        self.assertLess(preflight_idx, agy_review_idx)
        self.assertLess(agy_review_idx, app_token_idx)
        self.assertEqual(publish_idx, app_token_idx + 1)

        # App token minting must be gated on eligibility, non-dry-run, and client ID.
        condition = " ".join(str(app_token.get("if", "")).split())
        self.assertIn("steps.preflight.outputs.eligible == 'true'", condition)
        self.assertIn("steps.preflight.outputs.dry_run != 'true'", condition)
        self.assertIn("(inputs.app_client_id || vars.APP_CLIENT_ID) != ''", condition)
        self.assertIs(app_token.get("continue-on-error"), True)

        # Publish step preserves fallback token and captures mint outcome.
        self.assertEqual(
            publish["env"].get("GH_TOKEN"),
            "${{ steps.app_token.outputs.token || github.token }}",
        )
        self.assertEqual(
            publish["env"].get("APP_TOKEN_OUTCOME"),
            "${{ steps.app_token.outcome }}",
        )


@unittest.skipUnless(HAS_YAML, "PyYAML is required to inspect workflow YAML")
class TestFailedCiLogCollection(unittest.TestCase):
    REPO_ROOT = Path(__file__).resolve().parent.parent.parent
    WORKFLOWS = (
        (
            ".github/workflows/ci-autofix-agent.yml",
            "feenky-ci-autofix",
            "Checkout PR branch",
            "prepare",
            "Feenky CI Autofix",
        ),
        (
            ".github/workflows/chatops-agent.yml",
            "fix_ci",
            "Checkout PR branch",
            "prepare",
            "Feenky ChatOps",
        ),
        (
            ".github/workflows/implement-agent.yml",
            "builder",
            "Checkout repository working copy",
            "prepare",
            "Feenky Builder",
        ),
    )

    def _load_workflow(self, rel_path: str) -> dict:
        import yaml

        workflow_path = self.REPO_ROOT / rel_path
        with workflow_path.open("r", encoding="utf-8") as fh:
            return yaml.safe_load(fh)

    def _extract_log_collection_block(self, run_script: str) -> str:
        match = re.search(
            r"^[ \t]*warn_api_failure\(\) \{.*?"
            r'echo "\(no failed GitHub Actions logs available\)" > "\$\{RUNNER_TEMP\}/ci-failed\.log"\n'
            r"[ \t]*fi$",
            run_script,
            re.DOTALL | re.MULTILINE,
        )
        self.assertIsNotNone(match, "Could not find CI log collection block")
        return textwrap.dedent(match.group(0))

    def test_prepare_steps_use_github_token_with_actions_read(self) -> None:
        for rel_path, job_name, checkout_name, prepare_id, _wf_name in self.WORKFLOWS:
            with self.subTest(workflow=rel_path):
                data = self._load_workflow(rel_path)
                job = data["jobs"][job_name]
                self.assertEqual(job["permissions"].get("actions"), "read")

                steps = job["steps"]
                prepare = next(s for s in steps if s.get("id") == prepare_id)
                self.assertEqual(prepare["env"].get("GH_TOKEN"), "${{ github.token }}")

                checkout = next(s for s in steps if s.get("name") == checkout_name)
                self.assertEqual(
                    checkout["with"].get("token"),
                    "${{ steps.app_token.outputs.token }}",
                )

    def test_log_collection_happy_path_and_stderr_warnings(self) -> None:
        if shutil.which("jq") is None:
            self.skipTest("jq is required to run CI log collection shell block")

        cases = [
            (
                "happy_path",
                """#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == "api" && "$2" == *"/actions/runs?head_sha="* ]]; then
  cat <<'EOF'
{"workflow_runs":[{"id":42,"name":"CI","status":"completed","conclusion":"failure","created_at":"2027-01-01T00:00:00Z"}]}
EOF
elif [[ "$1" == "api" && "$2" == *"/actions/runs/42/jobs" ]]; then
  echo "lint (failure)"
elif [[ "$1" == "run" && "$2" == "view" && "$3" == "42" && "$4" == "-R" && "$5" == "mhoofman/feenky" && "$6" == "--log-failed" ]]; then
  echo "E501 line too long"
else
  echo "unexpected gh invocation: $*" >&2
  exit 2
fi
""",
            ),
            (
                "runs_api_failure",
                """#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == "api" && "$2" == *"/actions/runs?head_sha="* ]]; then
  echo "gh: Resource not accessible by integration (HTTP 403)" >&2
  exit 1
fi
echo "unexpected gh invocation: $*" >&2
exit 2
""",
            ),
            (
                "jobs_and_log_failure",
                """#!/usr/bin/env bash
set -euo pipefail
if [[ "$1" == "api" && "$2" == *"/actions/runs?head_sha="* ]]; then
  cat <<'EOF'
{"workflow_runs":[{"id":42,"name":"CI","status":"completed","conclusion":"failure","created_at":"2027-01-01T00:00:00Z"}]}
EOF
elif [[ "$1" == "api" && "$2" == *"/actions/runs/42/jobs" ]]; then
  echo "jobs 500 error" >&2
  exit 1
elif [[ "$1" == "run" && "$2" == "view" && "$3" == "42" && "$4" == "-R" && "$5" == "mhoofman/feenky" && "$6" == "--log-failed" ]]; then
  echo "logs 403 error" >&2
  exit 1
else
  echo "unexpected gh invocation: $*" >&2
  exit 2
fi
""",
            ),
        ]

        for rel_path, job_name, _checkout_name, prepare_id, wf_name in self.WORKFLOWS:
            data = self._load_workflow(rel_path)
            prepare = next(
                s for s in data["jobs"][job_name]["steps"] if s.get("id") == prepare_id
            )
            block = self._extract_log_collection_block(prepare["run"])

            for name, gh_script in cases:
                with self.subTest(workflow=rel_path, case=name), tempfile.TemporaryDirectory() as tmpdir:
                    tmp = Path(tmpdir)
                    bin_dir = tmp / "bin"
                    runner_temp = tmp / "runner_temp"
                    bin_dir.mkdir()
                    runner_temp.mkdir()

                    gh_stub = bin_dir / "gh"
                    gh_stub.write_text(gh_script, encoding="utf-8")
                    gh_stub.chmod(0o755)

                    env = {
                        **os.environ,
                        "PATH": f"{bin_dir}:{os.environ['PATH']}",
                        "RUNNER_TEMP": str(runner_temp),
                        "REPO": "mhoofman/feenky",
                        "HEAD_SHA": "abc1234",
                        "WORKFLOW_NAME": wf_name,
                    }
                    res = subprocess.run(
                        ["bash", "-euo", "pipefail", "-c", block],
                        env=env,
                        text=True,
                        capture_output=True,
                    )
                    self.assertEqual(
                        res.returncode, 0, msg=f"stdout={res.stdout}\nstderr={res.stderr}"
                    )
                    ci_log = (runner_temp / "ci-failed.log").read_text(encoding="utf-8")

                    if name == "happy_path":
                        self.assertNotIn("::warning::", res.stdout)
                        self.assertIn("=== Workflow: CI (run 42) ===", ci_log)
                        self.assertIn("lint (failure)", ci_log)
                        self.assertIn("E501 line too long", ci_log)
                    elif name == "runs_api_failure":
                        self.assertIn("::warning::Failed to list GitHub Actions runs", res.stdout)
                        self.assertIn("HTTP 403", res.stdout)
                        self.assertEqual(ci_log, "(no failed GitHub Actions logs available)\n")
                    else:
                        self.assertIn(
                            "::warning::Failed to fetch jobs for workflow run 42",
                            res.stdout,
                        )
                        self.assertIn("jobs 500 error", res.stdout)
                        self.assertIn(
                            "::warning::Failed to fetch failed logs for workflow run 42",
                            res.stdout,
                        )
                        self.assertIn("logs 403 error", res.stdout)
                        self.assertIn("=== Workflow: CI (run 42) ===", ci_log)
                        self.assertIn("(no failed logs available)", ci_log)
                        self.assertNotIn("::warning::", ci_log)


if __name__ == "__main__":
    unittest.main()
