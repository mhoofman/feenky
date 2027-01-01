from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import check_pr_checks as checks  # noqa: E402


class TestCheckPrChecks(unittest.TestCase):
    def test_all_passing_including_skipped_and_neutral(self) -> None:
        runs = [
            {"id": 1, "name": "lint", "status": "completed", "conclusion": "success"},
            {"id": 2, "name": "e2e", "status": "completed", "conclusion": "skipped"},
            {"id": 3, "name": "docs", "status": "completed", "conclusion": "neutral"},
        ]
        statuses = {"statuses": [{"id": 10, "context": "ci/external", "state": "success"}]}

        res = checks.evaluate(runs, statuses)
        self.assertEqual(res["state"], "success")
        self.assertEqual(res["total_checks"], 4)
        self.assertEqual(res["failed_checks"], [])
        self.assertEqual(res["pending_checks"], [])

    def test_pending_check_takes_precedence(self) -> None:
        runs = [
            {"id": 1, "name": "lint", "status": "completed", "conclusion": "failure"},
            {"id": 2, "name": "test", "status": "in_progress", "conclusion": None},
        ]
        res = checks.evaluate(runs)
        self.assertEqual(res["state"], "pending")
        self.assertEqual(res["pending_checks"], ["test (in_progress)"])
        self.assertEqual(res["failed_checks"], ["lint (failure)"])

    def test_failed_check_run_and_commit_status(self) -> None:
        runs = [
            {"id": 1, "name": "test", "status": "completed", "conclusion": "failure"},
        ]
        statuses = {"statuses": [{"id": 2, "context": "deploy-check", "state": "error"}]}
        res = checks.evaluate(runs, statuses)
        self.assertEqual(res["state"], "failure")
        self.assertIn("test (failure)", res["failed_checks"])
        self.assertIn("deploy-check (error)", res["failed_checks"])

    def test_deduplicates_reruns_by_latest(self) -> None:
        runs = [
            {
                "id": 10,
                "name": "test",
                "status": "completed",
                "conclusion": "failure",
                "completed_at": "2026-12-26T01:00:00Z",
            },
            {
                "id": 20,
                "name": "test",
                "status": "completed",
                "conclusion": "success",
                "completed_at": "2026-12-26T01:05:00Z",
            },
        ]
        res = checks.evaluate(runs)
        self.assertEqual(res["state"], "success")
        self.assertEqual(res["total_checks"], 1)
        self.assertEqual(res["failed_checks"], [])

    def test_excludes_agent_checks_and_custom_names(self) -> None:
        runs = [
            {"id": 1, "name": "Dependabot Agent", "status": "in_progress"},
            {"id": 2, "name": "agent", "status": "completed", "conclusion": "failure"},
            {"id": 3, "name": "dependabot-agent", "status": "queued"},
            {"id": 4, "name": "Feenky PR Review", "status": "in_progress"},
            {"id": 5, "name": "pr_review / Feenky PR Review", "status": "completed", "conclusion": "failure"},
            {"id": 6, "name": "ci_autofix / Feenky CI Autofix", "status": "completed", "conclusion": "failure"},
            {"id": 7, "name": "custom-ignored", "status": "completed", "conclusion": "failure"},
            {"id": 8, "name": "ci-build", "status": "completed", "conclusion": "success"},
        ]
        res = checks.evaluate(runs, exclude_names=["custom-ignored"])
        self.assertEqual(res["state"], "success")
        self.assertEqual(res["total_checks"], 1)
        self.assertEqual(res["passed_checks"], ["ci-build"])

    def test_zero_checks_returns_missing(self) -> None:
        res = checks.evaluate(
            [{"id": 1, "name": "Dependabot Agent", "status": "in_progress"}],
            {"statuses": []},
        )
        self.assertEqual(res["state"], "missing")
        self.assertEqual(res["total_checks"], 0)

    def test_cli_accepts_list_and_dict_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            runs_path = Path(tmp) / "runs.json"
            status_path = Path(tmp) / "status.json"
            out_json = Path(tmp) / "summary.json"
            out_gh = Path(tmp) / "gh.out"

            runs_path.write_text(
                json.dumps(
                    [
                        {
                            "id": 1,
                            "name": "lint",
                            "status": "completed",
                            "conclusion": "success",
                        }
                    ]
                ),
                encoding="utf-8",
            )
            status_path.write_text(json.dumps({"statuses": []}), encoding="utf-8")

            rc = checks.main(
                [
                    "--check-runs-json",
                    str(runs_path),
                    "--status-json",
                    str(status_path),
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(out_gh),
                ]
            )
            self.assertEqual(rc, 0)
            summary = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(summary["state"], "success")
            self.assertIn("state=success\n", out_gh.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
