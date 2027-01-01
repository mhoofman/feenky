import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import scout_proposals  # noqa: E402


class TestScoutProposals(unittest.TestCase):
    def test_is_duplicate_title(self) -> None:
        existing = ["Add structured logging to worker jobs", "Upgrade Ruby runtime"]
        self.assertTrue(
            scout_proposals.is_duplicate_title("add structured logging to worker jobs!", existing)
        )
        self.assertTrue(
            scout_proposals.is_duplicate_title(
                "Add structured logging to the worker jobs", existing
            )
        )
        self.assertFalse(
            scout_proposals.is_duplicate_title("Add retry backoff for SNS publishing", existing)
        )
        self.assertTrue(scout_proposals.is_duplicate_title("   ", existing))

    def test_build_prompt_injects_docs_and_rejects_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "AGENTS.md").write_text("# Agents\nKeep Python stdlib-only.", encoding="utf-8")
            (root / "ROADMAP.md").write_text(
                "# Roadmap\n## Non-Goals\n- No GraphQL.", encoding="utf-8"
            )
            prompt = scout_proposals.build_prompt(
                repo="mhoofman/feenky",
                repo_root=root,
                focus="process",
                max_proposals=2,
                file_tree="AGENTS.md\nROADMAP.md\nscripts/scout_proposals.py",
                git_log="abc1234 feat: initial commit",
                open_issues=[
                    {"number": 10, "title": "Add actor gate", "labels": [{"name": "enhancement"}]},
                    {
                        "number": 11,
                        "title": "PR should be excluded",
                        "pull_request": {"url": "https://example.com"},
                    },
                ],
                closed_proposals=[
                    {
                        "number": 7,
                        "title": "Switch to GraphQL API",
                        "comments": [
                            {"user": {"login": "mhoofman"}, "body": "Closing: out of scope."}
                        ],
                    }
                ],
                policy_file="../secrets.txt",
            )
            self.assertIn("Keep Python stdlib-only.", prompt)
            self.assertIn("No GraphQL.", prompt)
            self.assertIn("Read budget:", prompt)
            self.assertIn("## Repository File List", prompt)
            self.assertIn("scripts/scout_proposals.py", prompt)
            self.assertIn("Focus mode: `process`.", prompt)
            self.assertIn("#10 [enhancement] Add actor gate", prompt)
            self.assertNotIn("PR should be excluded", prompt)
            self.assertIn("#7 Switch to GraphQL API", prompt)
            self.assertIn("comment by @mhoofman: Closing: out of scope.", prompt)
            self.assertNotIn("secrets.txt", prompt)

    def test_select_proposals_deduplicates_and_caps(self) -> None:
        structured = {
            "summary": "Found a few ideas.",
            "proposals": [
                {
                    "title": "Add actor gate",
                    "category": "process",
                    "problem": "Dup of open issue",
                    "proposal": "Should be dropped.",
                    "affected_files": [],
                    "effort": "small",
                    "risk": "low",
                    "autonomy_tier": "tier-1",
                },
                {
                    "title": "Switch to GraphQL API",
                    "category": "feature",
                    "problem": "Dup of closed proposal",
                    "proposal": "Should be dropped.",
                    "affected_files": [],
                    "effort": "large",
                    "risk": "high",
                    "autonomy_tier": "tier-1",
                },
                {
                    "title": "Document retry policy for SNS notifications",
                    "category": "research",
                    "problem": "Retries are undocumented.",
                    "proposal": "Document backoff and DLQ behavior.",
                    "affected_files": ["ARCHITECTURE.md", "README.md"],
                    "effort": "small",
                    "risk": "low",
                    "autonomy_tier": "tier-0",
                },
                {
                    "title": "Document retry policy for SNS notifications!",
                    "category": "research",
                    "problem": "Intra-batch dup",
                    "proposal": "Should be dropped.",
                    "affected_files": [],
                    "effort": "small",
                    "risk": "low",
                    "autonomy_tier": "tier-0",
                },
                {
                    "title": "Add unit test for malformed schema JSON",
                    "category": "process",
                    "problem": "Edge case uncovered.",
                    "proposal": "Add negative test case.",
                    "affected_files": ["scripts/tests/test_validate.py"],
                    "effort": "small",
                    "risk": "low",
                    "autonomy_tier": "tier-1",
                },
            ],
            "skipped_reasons": ["No major bugs spotted."],
        }
        res = scout_proposals.select_proposals(
            structured,
            open_issues=[{"number": 10, "title": "Add actor gate"}],
            closed_proposals=[{"number": 7, "title": "Switch to GraphQL API"}],
            max_new=1,
            model_used="gemini-4-hydrogen",
        )
        self.assertEqual(len(res["selected"]), 1)
        picked = res["selected"][0]
        self.assertEqual(picked["title"], "Document retry policy for SNS notifications")
        self.assertEqual(picked["labels"], ["feenky:proposal", "research"])
        self.assertIn("<!-- feenky:scout-proposal -->", picked["body"])
        self.assertIn("`ARCHITECTURE.md`", picked["body"])
        self.assertIn("feenky:approved", picked["body"])
        self.assertIn("gemini-4-hydrogen", picked["body"])
        self.assertEqual(len(res["dropped"]), 4)
        self.assertEqual(res["dropped"][-1]["reason"], "Reached per-run/WIP cap")

    def test_cli_build_prompt_and_prepare_issues(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / "README.md").write_text("# Demo", encoding="utf-8")
            file_tree = tmp / "files.txt"
            file_tree.write_text("README.md\nMakefile\n", encoding="utf-8")
            git_log = tmp / "git.log"
            git_log.write_text("1234567 chore: setup\n", encoding="utf-8")
            open_issues = tmp / "open.json"
            open_issues.write_text("[]", encoding="utf-8")
            closed = tmp / "closed.json"
            closed.write_text("[]", encoding="utf-8")
            prompt_out = tmp / "prompt.txt"

            rc1 = scout_proposals.main(
                [
                    "build-prompt",
                    "--repo",
                    "mhoofman/demo",
                    "--repo-root",
                    str(tmp),
                    "--focus",
                    "feature",
                    "--max-proposals",
                    "2",
                    "--file-tree-file",
                    str(file_tree),
                    "--git-log-file",
                    str(git_log),
                    "--open-issues-json",
                    str(open_issues),
                    "--closed-proposals-json",
                    str(closed),
                    "--output-file",
                    str(prompt_out),
                ]
            )
            self.assertEqual(rc1, 0)
            prompt_text = prompt_out.read_text(encoding="utf-8")
            self.assertIn("# Demo", prompt_text)
            self.assertIn("## Repository File List", prompt_text)
            self.assertIn("Makefile", prompt_text)

            structured = tmp / "structured.json"
            structured.write_text(
                json.dumps(
                    {
                        "summary": "One idea",
                        "proposals": [
                            {
                                "title": "Add smoke test helper",
                                "category": "process",
                                "problem": "Manual checks.",
                                "proposal": "Automate smoke test.",
                                "affected_files": ["Makefile"],
                                "effort": "small",
                                "risk": "low",
                                "autonomy_tier": "tier-1",
                            }
                        ],
                        "skipped_reasons": [],
                    }
                ),
                encoding="utf-8",
            )
            plan_out = tmp / "plan.json"
            rc2 = scout_proposals.main(
                [
                    "prepare-issues",
                    "--structured-json",
                    str(structured),
                    "--open-issues-json",
                    str(open_issues),
                    "--closed-proposals-json",
                    str(closed),
                    "--max-new",
                    "2",
                    "--model-used",
                    "gemini-4-hydrogen",
                    "--output-json",
                    str(plan_out),
                ]
            )
            self.assertEqual(rc2, 0)
            plan = json.loads(plan_out.read_text(encoding="utf-8"))
            self.assertEqual(len(plan["selected"]), 1)
            self.assertEqual(plan["selected"][0]["labels"], ["feenky:proposal", "process"])

    def test_normalize_closed_proposals_graphql(self) -> None:
        payload = {
            "data": {
                "repository": {
                    "issues": {
                        "nodes": [
                            None,
                            {
                                "number": 15,
                                "title": "Enforce action SHA pinning",
                                "comments": {
                                    "nodes": [
                                        {"author": {"login": "alice"}, "body": "oldest"},
                                        None,
                                        {"author": {"login": "bob"}, "body": "second"},
                                        {"author": None, "body": "ghost note"},
                                        {"author": {"login": "feenky"}, "body": "closing note"},
                                    ]
                                },
                            },
                            {
                                "number": 12,
                                "title": "No comments yet",
                                "comments": {"nodes": []},
                            },
                        ]
                    }
                }
            }
        }
        normalized = scout_proposals.normalize_closed_proposals(payload)
        self.assertEqual(
            normalized,
            [
                {
                    "number": 15,
                    "title": "Enforce action SHA pinning",
                    "comments": [
                        {"user": {"login": "bob"}, "body": "second"},
                        {"user": {"login": "unknown"}, "body": "ghost note"},
                        {"user": {"login": "feenky"}, "body": "closing note"},
                    ],
                },
                {
                    "number": 12,
                    "title": "No comments yet",
                    "comments": [],
                },
            ],
        )

    def test_normalize_closed_proposals_invalid_inputs(self) -> None:
        for bad in (
            {"data": None},
            {"data": {"repository": None}},
            {"errors": [{"message": "boom"}]},
            None,
            "bad",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(scout_proposals.normalize_closed_proposals(bad), [])

    def test_normalize_closed_proposals_legacy_rest(self) -> None:
        rest_payload = [
            {
                "number": 99,
                "title": "Skip PR",
                "pull_request": {"url": "https://example.com"},
                "comments": [{"user": {"login": "alice"}, "body": "ignore"}],
            },
            {
                "number": 7,
                "title": "Switch to GraphQL API",
                "comments": [
                    {"user": {"login": "mhoofman"}, "body": "Closing: out of scope."},
                ],
            },
        ]
        self.assertEqual(
            scout_proposals.normalize_closed_proposals(rest_payload),
            [
                {
                    "number": 7,
                    "title": "Switch to GraphQL API",
                    "comments": [
                        {"user": {"login": "mhoofman"}, "body": "Closing: out of scope."},
                    ],
                }
            ],
        )

    def test_graphql_closed_proposals_end_to_end(self) -> None:
        graphql_payload = {
            "data": {
                "repository": {
                    "issues": {
                        "nodes": [
                            {
                                "number": 15,
                                "title": "Enforce action SHA pinning",
                                "comments": {
                                    "nodes": [
                                        {"author": {"login": "mhoofman"}, "body": "Looks good"},
                                        {"author": None, "body": "Deleted user feedback"},
                                    ]
                                },
                            }
                        ]
                    }
                }
            }
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "README.md").write_text("# Demo", encoding="utf-8")

            prompt = scout_proposals.build_prompt(
                repo="mhoofman/feenky",
                repo_root=root,
                closed_proposals=graphql_payload,
            )
            self.assertIn("#15 Enforce action SHA pinning", prompt)
            self.assertIn("comment by @mhoofman: Looks good", prompt)
            self.assertIn("comment by @unknown: Deleted user feedback", prompt)

            selected = scout_proposals.select_proposals(
                {
                    "summary": "Check dedup",
                    "proposals": [
                        {
                            "title": "Enforce action SHA pinning",
                            "category": "process",
                            "problem": "Dup",
                            "proposal": "Should be dropped.",
                            "affected_files": [],
                            "effort": "small",
                            "risk": "low",
                            "autonomy_tier": "tier-1",
                        }
                    ],
                },
                closed_proposals=graphql_payload,
            )
            self.assertEqual(selected["selected"], [])
            self.assertEqual(len(selected["dropped"]), 1)

            closed_file = root / "closed.json"
            closed_file.write_text(json.dumps(graphql_payload), encoding="utf-8")
            prompt_out = root / "prompt.txt"
            self.assertEqual(
                scout_proposals.main(
                    [
                        "build-prompt",
                        "--repo",
                        "mhoofman/feenky",
                        "--repo-root",
                        str(root),
                        "--closed-proposals-json",
                        str(closed_file),
                        "--output-file",
                        str(prompt_out),
                    ]
                ),
                0,
            )
            cli_prompt = prompt_out.read_text(encoding="utf-8")
            self.assertIn("#15 Enforce action SHA pinning", cli_prompt)
            self.assertIn("comment by @mhoofman: Looks good", cli_prompt)
            self.assertIn("comment by @unknown: Deleted user feedback", cli_prompt)

            structured = root / "structured.json"
            structured.write_text(
                json.dumps(
                    {
                        "summary": "One dup",
                        "proposals": [
                            {
                                "title": "Enforce action SHA pinning",
                                "category": "process",
                                "problem": "Dup",
                                "proposal": "Should be dropped.",
                                "affected_files": [],
                                "effort": "small",
                                "risk": "low",
                                "autonomy_tier": "tier-1",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            plan_out = root / "plan.json"
            self.assertEqual(
                scout_proposals.main(
                    [
                        "prepare-issues",
                        "--structured-json",
                        str(structured),
                        "--closed-proposals-json",
                        str(closed_file),
                        "--output-json",
                        str(plan_out),
                    ]
                ),
                0,
            )
            plan = json.loads(plan_out.read_text(encoding="utf-8"))
            self.assertEqual(plan["selected"], [])
            self.assertEqual(len(plan["dropped"]), 1)


if __name__ == "__main__":
    unittest.main()
