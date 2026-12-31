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

    def test_plan_includes_optional_branch_fields_for_rebase_only(self) -> None:
        open_prs = [
            {
                "number": 95,
                "user_login": "dependabot[bot]",
                "labels": [],
                "mergeable_state": "clean",
                "base_ref": "main",
                "head_ref": "dependabot/bundler/rack-3.1.4",
                "head_sha": "aaa111",
                "parsed_metadata": {
                    "package_ecosystem": "bundler",
                    "dependencies": [{"name": "rack", "new_version": "3.1.4"}],
                },
            },
            {
                "number": 96,
                "user_login": "dependabot[bot]",
                "labels": [],
                "mergeable_state": "clean",
                "base_ref": "main",
                "head_ref": "dependabot/bundler/rack-3.2.0",
                "head_sha": "bbb222",
                "parsed_metadata": {
                    "package_ecosystem": "bundler",
                    "dependencies": [{"name": "rack", "new_version": "3.2.0"}],
                },
            },
        ]
        actions = cleanup.plan(self.merged_pr, open_prs)
        self.assertEqual(
            actions,
            [
                {
                    "action": "close_superseded",
                    "pr_number": 95,
                    "reason": "Superseded by #100",
                },
                {
                    "action": "rebase",
                    "pr_number": 96,
                    "reason": "Same ecosystem (bundler) updated by #100",
                    "base_ref": "main",
                    "head_ref": "dependabot/bundler/rack-3.2.0",
                    "head_sha": "bbb222",
                },
            ],
        )

    def test_execute_git_rebase_dry_run_and_missing_context(self) -> None:
        actions = [
            {
                "action": "rebase",
                "pr_number": 96,
                "reason": "Same ecosystem (bundler) updated by #100",
                "base_ref": "main",
                "head_ref": "dependabot/bundler/rack-3.2.0",
                "head_sha": "oldsha",
            }
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            cleanup.execute(
                actions,
                repo="mhoofman/playtubes",
                dry_run=True,
            )
        self.assertIn("[DRY RUN] Would rebase PR #96 via git rebase", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

        stdout = io.StringIO()
        stderr = io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            cleanup.execute(
                actions,
                repo="mhoofman/playtubes",
            )
        self.assertIn("Skipping rebase for PR #96", stdout.getvalue())
        self.assertIn("local git context unavailable", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

    def test_execute_git_rebase_success_and_up_to_date(self) -> None:
        actions = [
            {
                "action": "rebase",
                "pr_number": 96,
                "reason": "Same ecosystem (bundler) updated by #100",
                "base_ref": "main",
                "head_ref": "dependabot/bundler/rack-3.2.0",
                "head_sha": "leasesha",
            }
        ]
        # Success pushes with force-with-lease.
        responses = [
            ("", "", 0),  # fetch
            ("", "", 0),  # checkout --detach
            ("origsha\n", "", 0),  # rev-parse HEAD (before)
            ("", "", 0),  # rebase
            ("newsha\n", "", 0),  # rev-parse HEAD (after)
            ("", "", 0),  # push --force-with-lease
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(cleanup, "git_capture", side_effect=responses) as mock_git,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(
                actions,
                repo="mhoofman/playtubes",
                git_dir="pr",
                bot_name="feenky[bot]",
                bot_email="123+feenky[bot]@users.noreply.github.com",
            )
        self.assertEqual(
            mock_git.call_args_list,
            [
                mock.call(
                    "pr",
                    "fetch",
                    "origin",
                    "refs/heads/main:refs/remotes/origin/main",
                    "refs/heads/dependabot/bundler/rack-3.2.0:refs/remotes/origin/dependabot/bundler/rack-3.2.0",
                ),
                mock.call(
                    "pr",
                    "checkout",
                    "--detach",
                    "refs/remotes/origin/dependabot/bundler/rack-3.2.0",
                ),
                mock.call("pr", "rev-parse", "HEAD"),
                mock.call(
                    "pr",
                    "-c",
                    "user.name=feenky[bot]",
                    "-c",
                    "user.email=123+feenky[bot]@users.noreply.github.com",
                    "rebase",
                    "refs/remotes/origin/main",
                ),
                mock.call("pr", "rev-parse", "HEAD"),
                mock.call(
                    "pr",
                    "push",
                    "--force-with-lease=refs/heads/dependabot/bundler/rack-3.2.0:leasesha",
                    "origin",
                    "HEAD:refs/heads/dependabot/bundler/rack-3.2.0",
                ),
            ],
        )
        self.assertIn("Rebasing PR #96 via git rebase", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

        # Already up to date skips push.
        up_to_date_responses = [
            ("", "", 0),
            ("", "", 0),
            ("samesha\n", "", 0),
            ("", "", 0),
            ("samesha\n", "", 0),
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(
                cleanup, "git_capture", side_effect=up_to_date_responses
            ) as mock_git,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(
                actions,
                repo="mhoofman/playtubes",
                git_dir="pr",
            )
        self.assertEqual(mock_git.call_count, 5)
        self.assertIn("already up to date", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

    def test_execute_git_rebase_conflict_and_unexpected_errors(self) -> None:
        actions = [
            {
                "action": "rebase",
                "pr_number": 96,
                "reason": "Same ecosystem (bundler) updated by #100",
                "base_ref": "main",
                "head_ref": "dependabot/bundler/rack-3.2.0",
                "head_sha": "leasesha",
            }
        ]
        # Conflict runs rebase --abort and stays silent on stderr.
        conflict_responses = [
            ("", "", 0),  # fetch
            ("", "", 0),  # checkout
            ("origsha\n", "", 0),  # rev-parse
            ("", "CONFLICT (content): Merge conflict in Gemfile.lock", 1),  # rebase
            ("", "", 0),  # rebase --abort
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(
                cleanup, "git_capture", side_effect=conflict_responses
            ) as mock_git,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(
                actions,
                repo="mhoofman/playtubes",
                git_dir="pr",
            )
        self.assertEqual(mock_git.call_args_list[-1], mock.call("pr", "rebase", "--abort"))
        self.assertIn("Skipping rebase for PR #96", stdout.getvalue())
        self.assertEqual(stderr.getvalue(), "")

        # Unexpected rebase failure runs rebase --abort and logs to stderr.
        err_responses = [
            ("", "", 0),
            ("", "", 0),
            ("origsha\n", "", 0),
            ("", "fatal: unable to read tree", 128),
            ("", "", 0),
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(
                cleanup, "git_capture", side_effect=err_responses
            ) as mock_git,
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(
                actions,
                repo="mhoofman/playtubes",
                git_dir="pr",
            )
        self.assertEqual(mock_git.call_args_list[-1], mock.call("pr", "rebase", "--abort"))
        self.assertIn("git rebase for PR #96 failed (exit 128)", stderr.getvalue())

        # Unexpected push failure logs to stderr.
        push_err_responses = [
            ("", "", 0),
            ("", "", 0),
            ("origsha\n", "", 0),
            ("", "", 0),
            ("newsha\n", "", 0),
            ("", "error: failed to push some refs", 1),
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with (
            mock.patch.object(cleanup, "git_capture", side_effect=push_err_responses),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
        ):
            cleanup.execute(
                actions,
                repo="mhoofman/playtubes",
                git_dir="pr",
            )
        self.assertIn("git push for PR #96 failed (exit 1)", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
