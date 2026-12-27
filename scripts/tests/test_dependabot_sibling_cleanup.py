from __future__ import annotations

import io
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import dependabot_sibling_cleanup as cleanup  # noqa: E402


class TestDependabotSiblingCleanup(unittest.TestCase):
    def setUp(self) -> None:
        self.merged_pr = {
            "number": 100,
            "package_ecosystem": "bundler",
            "dependencies": [
                {"name": "rack", "new_version": "3.1.5"},
                {"name": "nokogiri", "new_version": "1.18.2"},
            ],
        }

    def test_version_lte_edge_cases(self) -> None:
        self.assertTrue(cleanup.version_lte("1.2.0", "1.10.0"))
        self.assertFalse(cleanup.version_lte("1.10.0", "1.2.0"))
        self.assertTrue(cleanup.version_lte("1.2.3-rc.1", "1.2.3"))
        self.assertFalse(cleanup.version_lte("1.2.3", "1.2.3-rc.1"))
        self.assertTrue(cleanup.version_lte("v1.2.3-rc.2", "v1.2.3-rc.10"))
        self.assertTrue(cleanup.version_lte("v1.2", "1.2.0"))
        self.assertTrue(cleanup.version_lte("abc123", "abc123"))
        self.assertFalse(cleanup.version_lte("abc123", "def456"))

    def test_closes_superseded_sibling_pr(self) -> None:
        open_prs = [
            {
                "number": 95,
                "user_login": "dependabot[bot]",
                "labels": [],
                "mergeable_state": "clean",
                "parsed_metadata": {
                    "package_ecosystem": "bundler",
                    "dependencies": [{"name": "rack", "new_version": "3.1.4"}],
                },
            }
        ]
        actions = cleanup.plan(self.merged_pr, open_prs)
        self.assertEqual(
            actions,
            [
                {
                    "action": "close_superseded",
                    "pr_number": 95,
                    "reason": "Superseded by #100",
                }
            ],
        )

    def test_rebases_higher_version_or_extra_package(self) -> None:
        open_prs = [
            {
                "number": 96,
                "user_login": "dependabot[bot]",
                "labels": [],
                "mergeable_state": "clean",
                "parsed_metadata": {
                    "package_ecosystem": "bundler",
                    "dependencies": [{"name": "rack", "new_version": "3.2.0"}],
                },
            },
            {
                "number": 97,
                "user_login": "dependabot[bot]",
                "labels": [],
                "mergeable_state": "clean",
                "parsed_metadata": {
                    "package_ecosystem": "bundler",
                    "dependencies": [
                        {"name": "rack", "new_version": "3.1.4"},
                        {"name": "puma", "new_version": "6.5.0"},
                    ],
                },
            },
        ]
        actions = cleanup.plan(self.merged_pr, open_prs)
        self.assertEqual(
            [(a["action"], a["pr_number"]) for a in actions],
            [("rebase", 96), ("rebase", 97)],
        )

    def test_rebases_dirty_or_behind_cross_ecosystem_only(self) -> None:
        open_prs = [
            {
                "number": 98,
                "user_login": "dependabot[bot]",
                "labels": [],
                "mergeable_state": "dirty",
                "parsed_metadata": {
                    "package_ecosystem": "npm_and_yarn",
                    "dependencies": [{"name": "cypress", "new_version": "15.16.0"}],
                },
            },
            {
                "number": 99,
                "user_login": "dependabot[bot]",
                "labels": [],
                "mergeable_state": "clean",
                "parsed_metadata": {
                    "package_ecosystem": "github_actions",
                    "dependencies": [
                        {"name": "actions/checkout", "new_version": "7.0.1"}
                    ],
                },
            },
        ]
        actions = cleanup.plan(self.merged_pr, open_prs)
        self.assertEqual(
            [(a["action"], a["pr_number"]) for a in actions],
            [("rebase", 98)],
        )

    def test_skips_needs_human_prs(self) -> None:
        open_prs = [
            {
                "number": 101,
                "user_login": "dependabot[bot]",
                "labels": ["dependabot:needs-human"],
                "mergeable_state": "dirty",
                "parsed_metadata": {
                    "package_ecosystem": "bundler",
                    "dependencies": [{"name": "puma", "new_version": "6.5.0"}],
                },
            },
            {
                "number": 102,
                "user_login": "dependabot[bot]",
                "labels": ["security:needs-human"],
                "mergeable_state": "behind",
                "parsed_metadata": {
                    "package_ecosystem": "bundler",
                    "dependencies": [{"name": "puma", "new_version": "6.5.1"}],
                },
            },
        ]
        self.assertEqual(cleanup.plan(self.merged_pr, open_prs), [])

    def test_execute_closes_superseded_pr(self) -> None:
        actions = [
            {
                "action": "close_superseded",
                "pr_number": 95,
                "reason": "Superseded by #100",
            }
        ]
        stdout = io.StringIO()
        with (
            mock.patch.object(cleanup, "gh_exec", return_value=True) as mock_exec,
            redirect_stdout(stdout),
        ):
            cleanup.execute(actions, repo="mhoofman/playtubes")

        self.assertEqual(
            mock_exec.call_args_list,
            [
                mock.call(
                    "pr",
                    "comment",
                    "95",
                    "-R",
                    "mhoofman/playtubes",
                    "--body",
                    "Closing automatically: Superseded by #100.",
                ),
                mock.call("pr", "close", "95", "-R", "mhoofman/playtubes"),
            ],
        )
        self.assertIn("Closing superseded PR #95", stdout.getvalue())

    def test_execute_rebases_and_handles_conflict_and_unexpected_error(self) -> None:
        rebase_actions = [
            {
                "action": "rebase",
                "pr_number": 96,
                "reason": "Same ecosystem (bundler) updated by #100",
            }
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(
                cleanup, "gh_capture", return_value=("updated", "", 0)
            ) as mock_cap,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(rebase_actions, repo="mhoofman/playtubes")
        mock_cap.assert_called_once_with(
            "pr", "update-branch", "96", "-R", "mhoofman/playtubes", "--rebase"
        )
        self.assertIn("Rebasing PR #96", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

        # Conflict 422 is non-fatal and silent on stderr
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(
                cleanup,
                "gh_capture",
                return_value=("", "HTTP 422: There are merge conflicts", 1),
            ),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(rebase_actions, repo="mhoofman/playtubes")
        self.assertIn("Skipping rebase for PR #96", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

        # Unexpected 500 logs warning to stderr
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(
                cleanup,
                "gh_capture",
                return_value=("", "HTTP 500: Internal Server Error", 1),
            ),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(rebase_actions, repo="mhoofman/playtubes")
        self.assertIn("failed (exit 1)", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
