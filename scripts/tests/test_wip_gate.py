import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import wip_gate  # noqa: E402


class TestWipGate(unittest.TestCase):
    def test_counts_only_open_proposal_issues(self) -> None:
        issues = [
            {"number": 10, "state": "open", "labels": [{"name": "feenky:proposal"}]},
            {"number": 11, "state": "closed", "labels": [{"name": "feenky:proposal"}]},
            {
                "number": 12,
                "state": "open",
                "labels": ["feenky:proposal"],
                "pull_request": {"url": "https://api.github.com/pulls/12"},
            },
            {"number": 13, "state": "open", "labels": [{"name": "enhancement"}]},
            {"number": 14, "state": "open", "labels": [{"name": "Feenky:Proposal"}]},
        ]
        res = wip_gate.evaluate(issues=issues, max_proposals=3)
        self.assertTrue(res["allowed"])
        self.assertTrue(res["proposals"]["checked"])
        self.assertFalse(res["prs"]["checked"])
        self.assertEqual(res["proposals"]["count"], 2)
        self.assertEqual(res["proposals"]["remaining"], 1)
        self.assertEqual(res["proposals"]["numbers"], [10, 14])

        at_cap = wip_gate.evaluate(issues=issues, max_proposals=2)
        self.assertFalse(at_cap["allowed"])
        self.assertEqual(at_cap["proposals"]["remaining"], 0)
        self.assertIn("reached WIP limit", at_cap["reasons"][0])

    def test_feenky_pr_detection_excludes_dependabot_and_human_prs(self) -> None:
        prs = [
            {
                "number": 20,
                "state": "open",
                "user": {"login": "dependabot[bot]"},
                "head": {"ref": "dependabot/docker/python-3.15"},
                "labels": [{"name": "dependencies"}],
            },
            {
                "number": 21,
                "state": "open",
                "user": {"login": "mhoofman"},
                "head": {"ref": "dependabot/github-actions/checkout"},
                "labels": [{"name": "feenky:ready"}],
            },
            {
                "number": 22,
                "state": "open",
                "user": {"login": "mhoofman"},
                "head": {"ref": "feature/human-work"},
                "labels": [{"name": "enhancement"}],
            },
            {
                "number": 23,
                "state": "open",
                "user": {"login": "mhoofman"},
                "head": {"ref": "feenky/issue-42"},
                "labels": [],
            },
            {
                "number": 24,
                "state": "open",
                "user": {"login": "feenky[bot]"},
                "head": {"ref": "bot/update"},
                "labels": [],
            },
            {
                "number": 25,
                "state": "open",
                "user": {"login": "mhoofman"},
                "head": {"ref": "fix/ci"},
                "labels": [{"name": "feenky:autofix"}],
            },
            {
                "number": 26,
                "state": "closed",
                "user": {"login": "feenky[bot]"},
                "head": {"ref": "feenky/issue-99"},
                "labels": [{"name": "feenky:ready"}],
            },
        ]
        res = wip_gate.evaluate(prs=prs, max_open_prs=4, feenky_actors=["feenky[bot]"])
        self.assertTrue(res["allowed"])
        self.assertEqual(res["prs"]["numbers"], [23, 24, 25])
        self.assertEqual(res["prs"]["remaining"], 1)

        capped = wip_gate.evaluate(prs=prs, max_open_prs=3, feenky_actors=["feenky[bot]"])
        self.assertFalse(capped["allowed"])
        self.assertEqual(capped["prs"]["remaining"], 0)

    def test_zero_limits_and_missing_inputs_fail_safely(self) -> None:
        empty = wip_gate.evaluate()
        self.assertFalse(empty["allowed"])
        self.assertIn("No issues or pull requests data", empty["reasons"][0])

        zero_prop = wip_gate.evaluate(issues=[], max_proposals=0)
        self.assertFalse(zero_prop["allowed"])
        self.assertIn("disallows new proposals", zero_prop["reasons"][0])

        zero_pr = wip_gate.evaluate(prs=[], max_open_prs=-1)
        self.assertFalse(zero_pr["allowed"])
        self.assertIn("disallows new PRs", zero_pr["reasons"][0])

    def test_cli_outputs_json_and_github_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            issues_file = tmp / "issues.json"
            prs_file = tmp / "prs.json"
            out_json = tmp / "result.json"
            gh_out = tmp / "gh_output.txt"

            issues_file.write_text(
                json.dumps([{"number": 1, "state": "open", "labels": ["feenky:proposal"]}]),
                encoding="utf-8",
            )
            prs_file.write_text(
                json.dumps(
                    [
                        {
                            "number": 2,
                            "state": "open",
                            "user": {"login": "feenky[bot]"},
                            "head": {"ref": "feenky/issue-1"},
                            "labels": [],
                        }
                    ]
                ),
                encoding="utf-8",
            )

            rc = wip_gate.main(
                [
                    "--issues-json",
                    str(issues_file),
                    "--prs-json",
                    str(prs_file),
                    "--max-proposals",
                    "3",
                    "--max-open-prs",
                    "1",
                    "--feenky-actor",
                    "feenky[bot]",
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(gh_out),
                ]
            )
            self.assertEqual(rc, 0)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertFalse(parsed["allowed"])
            self.assertEqual(parsed["proposals"]["count"], 1)
            self.assertEqual(parsed["prs"]["count"], 1)

            gh_text = gh_out.read_text(encoding="utf-8")
            self.assertIn("allowed=false\n", gh_text)
            self.assertIn("open_proposals=1\n", gh_text)
            self.assertIn("remaining_proposals=2\n", gh_text)
            self.assertIn("open_prs=1\n", gh_text)
            self.assertIn("remaining_prs=0\n", gh_text)


if __name__ == "__main__":
    unittest.main()
