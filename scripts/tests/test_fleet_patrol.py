"""Unit tests for scripts/fleet_patrol.py."""

from __future__ import annotations

import base64
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fleet_patrol

SHA_V140 = "d50997ca62651c0ab45d5e72f83cdab4856ccb8d"
SHA_V120 = "1970cf8a4bfab63e005cbf485bd87e354eae730d"


class TestParseRepos(unittest.TestCase):
    def test_parses_commas_whitespace_and_deduplicates(self) -> None:
        raw = "mhoofman/feenky, mhoofman/playtubes\nmhoofman/live_timing  mhoofman/Feenky"
        self.assertEqual(
            fleet_patrol.parse_repos(raw),
            ["mhoofman/feenky", "mhoofman/playtubes", "mhoofman/live_timing"],
        )

    def test_rejects_invalid_repo_format(self) -> None:
        with self.assertRaises(ValueError):
            fleet_patrol.parse_repos("mhoofman/feenky,not-a-repo")


class TestSelectLatestSemverTag(unittest.TestCase):
    def test_skips_floating_major_and_prerelease_tags(self) -> None:
        tags = [
            {"name": "v1", "commit": {"sha": SHA_V140}},
            {"name": "v1.5.0-rc.1", "commit": {"sha": "1" * 40}},
            {"name": "v1.4.0", "commit": {"sha": SHA_V140}},
            {"name": "v1.3.0", "commit": {"sha": "2" * 40}},
        ]
        self.assertEqual(
            fleet_patrol.select_latest_semver_tag(tags),
            ("v1.4.0", SHA_V140),
        )

    def test_returns_none_when_empty(self) -> None:
        self.assertEqual(fleet_patrol.select_latest_semver_tag([]), (None, None))


class TestExtractFeenkyWorkflowRefs(unittest.TestCase):
    def test_classifies_refs_and_ignores_comments_local_and_third_party(self) -> None:
        workflow = f"""
name: Test
jobs:
  a:
    # uses: mhoofman/feenky/.github/workflows/ignored.yml@{SHA_V120}
    uses: mhoofman/feenky/.github/workflows/dependabot-agent.yml@{SHA_V120} # v1.2.0
  b:
    uses: mhoofman/feenky/.github/workflows/scout-agent.yml@{SHA_V140} # v1.4.0
  c:
    uses: mhoofman/feenky/.github/workflows/chatops-agent.yml@v1
  d:
    uses: mhoofman/feenky/.github/workflows/pr-review-agent.yml@v1.2.0
  e:
    uses: ./.github/workflows/local.yml
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: mhoofman/feenky/actions/run-agy@main
"""
        refs = fleet_patrol.extract_feenky_workflow_refs(
            "caller.yml",
            workflow,
            latest_feenky_sha=SHA_V140,
            latest_feenky_tag="v1.4.0",
        )
        statuses = {r["target"].split("/")[-1]: (r["status"], r["comment"]) for r in refs}
        self.assertEqual(
            statuses,
            {
                "dependabot-agent.yml": ("drifted", "v1.2.0"),
                "scout-agent.yml": ("up_to_date", "v1.4.0"),
                "chatops-agent.yml": ("floating", ""),
                "pr-review-agent.yml": ("drifted", ""),
                "run-agy": ("unpinned", ""),
            },
        )


class TestEvaluateRepoSnapshot(unittest.TestCase):
    def test_categorizes_items_alerts_drift_and_unreleased(self) -> None:
        items = [
            {
                "number": 10,
                "title": "Urgent PR",
                "html_url": "https://github.com/mhoofman/private-app/pull/10",
                "pull_request": {},
                "user": {"login": "dependabot[bot]"},
                "labels": [{"name": "dependabot:needs-human"}],
                "updated_at": "2027-01-01T00:00:00Z",
            },
            {
                "number": 11,
                "title": "Improve caching",
                "html_url": "https://github.com/mhoofman/private-app/issues/11",
                "user": {"login": "feenky[bot]"},
                "labels": [{"name": "feenky:proposal"}],
                "created_at": "2026-12-20T00:00:00Z",
                "updated_at": "2026-12-21T00:00:00Z",
            },
            {
                "number": 12,
                "title": "Approved feature",
                "html_url": "https://github.com/mhoofman/private-app/issues/12",
                "user": {"login": "feenky[bot]"},
                "labels": [
                    {"name": "feenky:proposal"},
                    {"name": "feenky:approved"},
                    {"name": "needs-human"},
                ],
            },
        ]
        alerts = [
            {"state": "open", "security_advisory": {"severity": "high"}},
            {"state": "open", "security_vulnerability": {"severity": "critical"}},
            {"state": "dismissed", "security_advisory": {"severity": "low"}},
        ]
        refs = [
            {
                "workflow_file": "dependabot-agent.yml",
                "target": "mhoofman/feenky/.github/workflows/dependabot-agent.yml",
                "ref": SHA_V120,
                "comment": "v1.2.0",
                "status": "drifted",
                "latest_sha": SHA_V140,
                "latest_tag": "v1.4.0",
            }
        ]
        snap = fleet_patrol.evaluate_repo_snapshot(
            "mhoofman/private-app",
            repo_meta={"private": True, "archived": False, "default_branch": "main"},
            issues_and_prs=items,
            security_alerts=alerts,
            workflow_refs=refs,
            latest_tag="v1.2.0",
            commits_ahead=3,
        )
        self.assertTrue(snap["needs_attention"])
        self.assertEqual([i["number"] for i in snap["needs_human"]], [10, 12])
        self.assertEqual([i["number"] for i in snap["proposals"]], [11, 12])
        self.assertTrue(snap["proposals"][1]["approved"])
        self.assertEqual([i["number"] for i in snap["dependabot_prs"]], [10])
        self.assertEqual(snap["security_alerts"]["count"], 2)
        self.assertEqual(snap["security_alerts"]["by_severity"]["high"], 1)
        self.assertEqual(snap["security_alerts"]["by_severity"]["critical"], 1)
        self.assertEqual(len(snap["drifted_refs"]), 1)
        self.assertEqual(snap["unreleased"]["commits_ahead"], 3)

    def test_archived_repo_is_not_flagged(self) -> None:
        snap = fleet_patrol.evaluate_repo_snapshot(
            "mhoofman/puma-metrics",
            repo_meta={"private": False, "archived": True, "default_branch": "main"},
        )
        self.assertFalse(snap["needs_attention"])
        self.assertTrue(snap["archived"])

    def test_missing_repo_meta_fails_closed_as_private(self) -> None:
        snap = fleet_patrol.evaluate_repo_snapshot(
            "mhoofman/unknown",
            repo_meta=None,
            access_error="HTTP 404 (not found or App not installed)",
        )
        self.assertTrue(snap["private"])
        self.assertTrue(snap["needs_attention"])


class TestRenderers(unittest.TestCase):
    def _sample_report(self) -> dict:
        private_snap = fleet_patrol.evaluate_repo_snapshot(
            "mhoofman/secret-repo",
            repo_meta={"private": True, "archived": False, "default_branch": "main"},
            issues_and_prs=[
                {
                    "number": 99,
                    "title": "TOP_SECRET_PRIVATE_ISSUE_TITLE",
                    "html_url": "https://github.com/mhoofman/secret-repo/issues/99",
                    "labels": [{"name": "feenky:proposal"}, {"name": "needs-human"}],
                },
                {
                    "number": 100,
                    "title": "TOP_SECRET_DEPENDABOT_BUMP",
                    "html_url": "https://github.com/mhoofman/secret-repo/pull/100",
                    "pull_request": {},
                    "user": {"login": "dependabot[bot]"},
                    "labels": [],
                },
            ],
            security_alerts_status="disabled",
            workflow_refs=[
                {
                    "workflow_file": "secret-workflow.yml",
                    "ref": SHA_V120,
                    "comment": "v1.2.0",
                    "status": "drifted",
                    "latest_sha": SHA_V140,
                    "latest_tag": "v1.4.0",
                }
            ],
            latest_tag="v1.0.0",
            commits_ahead=2,
        )
        public_snap = fleet_patrol.evaluate_repo_snapshot(
            "mhoofman/feenky",
            repo_meta={"private": False, "archived": False, "default_branch": "main"},
            issues_and_prs=[
                {
                    "number": 6,
                    "title": "PUBLIC_ROADMAP_ITEM",
                    "html_url": "https://github.com/mhoofman/feenky/issues/6",
                    "labels": [{"name": "feenky:proposal"}],
                }
            ],
            security_alerts_status="forbidden",
            latest_tag="v1.4.0",
            commits_ahead=0,
        )
        return {
            "generated_at": "2027-01-01T00:00:00Z",
            "feenky_repo": "mhoofman/feenky",
            "latest_feenky_tag": "v1.4.0",
            "latest_feenky_sha": SHA_V140,
            "repos": [public_snap, private_snap],
        }

    def test_public_summary_redacts_private_details(self) -> None:
        summary = fleet_patrol.render_public_summary(
            self._sample_report(),
            redact_private=True,
        )
        # Private counts appear in table
        self.assertIn(
            "| `mhoofman/secret-repo` | private | attention | 1 | 1 | 1 | disabled | 1 | +2 (v1.0.0) |",
            summary,
        )
        # Private titles, URLs, numbers, and workflow filenames MUST NOT leak
        for forbidden in (
            "TOP_SECRET_PRIVATE_ISSUE_TITLE",
            "TOP_SECRET_DEPENDABOT_BUMP",
            "github.com/mhoofman/secret-repo",
            "secret-workflow.yml",
            "#99",
            "#100",
        ):
            self.assertNotIn(forbidden, summary)
        # Redaction notice and public item details DO appear
        self.assertIn("redacted from public logs", summary)
        self.assertIn("PUBLIC_ROADMAP_ITEM", summary)

    def test_public_summary_can_disable_redaction_when_requested(self) -> None:
        summary = fleet_patrol.render_public_summary(
            self._sample_report(),
            redact_private=False,
        )
        self.assertIn("TOP_SECRET_PRIVATE_ISSUE_TITLE", summary)
        self.assertIn("secret-workflow.yml", summary)
        self.assertNotIn("redacted from public logs", summary)


class TestCollectCLI(unittest.TestCase):
    def test_collect_cli_end_to_end_with_mocked_client(self) -> None:
        wf_b64 = base64.b64encode(
            f"uses: mhoofman/feenky/.github/workflows/dependabot-agent.yml@{SHA_V120} # v1.2.0\n".encode()
        ).decode()

        def fake_get_json(self: fleet_patrol.GitHubClient, path: str):
            if path == "/repos/mhoofman/feenky/tags?per_page=30":
                return [{"name": "v1.4.0", "commit": {"sha": SHA_V140}}]
            if path == "/repos/mhoofman/playtubes":
                return {"private": True, "archived": False, "default_branch": "main"}
            if path == "/repos/mhoofman/playtubes/issues?state=open&per_page=100&page=1":
                return [
                    {
                        "number": 7,
                        "title": "PRIVATE_DO_NOT_LEAK",
                        "html_url": "https://github.com/mhoofman/playtubes/issues/7",
                        "labels": [{"name": "needs-human"}],
                    }
                ]
            if path == "/repos/mhoofman/playtubes/dependabot/alerts?state=open&per_page=100":
                raise fleet_patrol.GitHubAPIError(403, "Dependabot alerts are disabled")
            if path == "/repos/mhoofman/playtubes/contents/.github/workflows":
                return [{"name": "dependabot-agent.yml", "type": "file"}]
            if path == "/repos/mhoofman/playtubes/contents/.github/workflows/dependabot-agent.yml":
                return {"content": wf_b64}
            if path == "/repos/mhoofman/playtubes/tags?per_page=30":
                return [{"name": "v1.2.1", "commit": {"sha": "a" * 40}}]
            if path == "/repos/mhoofman/playtubes/compare/v1.2.1...main":
                return {"ahead_by": 1}
            raise fleet_patrol.GitHubAPIError(404, "not found")

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pub_file = tmp / "public.md"
            out_file = tmp / "gh_output.txt"

            with mock.patch.object(fleet_patrol.GitHubClient, "get_json", fake_get_json):
                rc = fleet_patrol.main(
                    [
                        "collect",
                        "--repos",
                        "mhoofman/playtubes",
                        "--redact-private",
                        "--public-summary-file",
                        str(pub_file),
                        "--github-output",
                        str(out_file),
                    ]
                )
            self.assertEqual(rc, 0)
            public_md = pub_file.read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE_DO_NOT_LEAK", public_md)
            self.assertIn("mhoofman/playtubes", public_md)
            self.assertIn("redacted from public logs", public_md)

            gh_out = out_file.read_text(encoding="utf-8")
            self.assertIn("repos_scanned=1", gh_out)
            self.assertIn("attention_count=1", gh_out)
            self.assertIn("repos_with_errors=0", gh_out)
            self.assertIn("has_attention=true", gh_out)
            self.assertIn("latest_feenky_tag=v1.4.0", gh_out)
            self.assertNotIn("should_notify=", gh_out)


if __name__ == "__main__":
    unittest.main()
