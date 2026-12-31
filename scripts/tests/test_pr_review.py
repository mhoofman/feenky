from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS_DIR = str(REPO_ROOT / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import pr_review  # noqa: E402


def _make_pr(
    number: int = 42,
    *,
    title: str = "feat(core): add helper",
    state: str = "open",
    head_repo: str | None = "mhoofman/feenky",
    head_ref: str = "feat/helper",
    head_sha: str = "abc1234567890",
    base_ref: str = "main",
    author: str = "mhoofman",
    draft: bool = False,
    labels: list[str] | None = None,
    body: str = "Summary of change.",
) -> dict:
    return {
        "number": number,
        "title": title,
        "state": state,
        "draft": draft,
        "body": body,
        "html_url": f"https://github.com/mhoofman/feenky/pull/{number}",
        "user": {"login": author},
        "head": {
            "ref": head_ref,
            "sha": head_sha,
            "repo": {"full_name": head_repo} if head_repo is not None else None,
        },
        "base": {"ref": base_ref},
        "labels": [{"name": name} for name in (labels or [])],
    }


def _valid_payload(**overrides) -> dict:
    payload = {
        "verdict": "APPROVE_ADVISORY",
        "risk_level": "low",
        "summary": "Clean change with good unit tests.",
        "findings": [],
        "codeowners_touched": [],
        "label_check": {"status": "not_applicable", "notes": ""},
        "test_coverage_notes": "Added unit tests covering edge cases.",
        "suppressed_nitpicks_count": 2,
    }
    payload.update(overrides)
    return payload


class TestPrReview(unittest.TestCase):
    def test_schema_file_has_expected_structure_without_union_types(self) -> None:
        schema_path = REPO_ROOT / "schemas" / "pr-review.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(schema["type"], "object")
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(
            set(schema["required"]),
            {
                "verdict",
                "risk_level",
                "summary",
                "findings",
                "codeowners_touched",
                "label_check",
                "test_coverage_notes",
                "suppressed_nitpicks_count",
            },
        )
        self.assertEqual(schema["properties"]["verdict"]["enum"], list(pr_review.VALID_VERDICTS))
        self.assertEqual(
            schema["properties"]["risk_level"]["enum"], list(pr_review.VALID_RISK_LEVELS)
        )
        finding_props = schema["properties"]["findings"]["items"]["properties"]
        self.assertEqual(finding_props["line"]["type"], "integer")
        self.assertEqual(finding_props["severity"]["enum"], list(pr_review.VALID_SEVERITIES))
        self.assertEqual(finding_props["category"]["enum"], list(pr_review.VALID_CATEGORIES))
        self.assertEqual(
            schema["properties"]["label_check"]["properties"]["status"]["enum"],
            list(pr_review.VALID_LABEL_CHECK_STATUSES),
        )

    def test_validate_review_payload_accepts_valid_and_rejects_invalid(self) -> None:
        ok = pr_review.validate_review_payload(_valid_payload())
        self.assertTrue(ok["valid"])
        self.assertEqual(ok["errors"], [])

        # Missing required key
        missing = _valid_payload()
        del missing["summary"]
        self.assertFalse(pr_review.validate_review_payload(missing)["valid"])

        # Extra top-level key
        extra = _valid_payload(extra_field=123)
        self.assertFalse(pr_review.validate_review_payload(extra)["valid"])

        # Bad enum
        bad_enum = _valid_payload(verdict="SHIP_IT")
        self.assertFalse(pr_review.validate_review_payload(bad_enum)["valid"])

        # Boolean rejected where int is required (bool subclasses int in Python)
        bool_nit = _valid_payload(suppressed_nitpicks_count=True)
        self.assertFalse(pr_review.validate_review_payload(bool_nit)["valid"])

        bool_line = _valid_payload(
            findings=[
                {
                    "severity": "warning",
                    "category": "tests",
                    "path": "scripts/foo.py",
                    "line": False,
                    "title": "Missing test",
                    "details": "Add test for error path.",
                }
            ]
        )
        self.assertFalse(pr_review.validate_review_payload(bool_line)["valid"])

        neg_line = _valid_payload(
            findings=[
                {
                    "severity": "warning",
                    "category": "tests",
                    "path": "scripts/foo.py",
                    "line": -1,
                    "title": "Bad line",
                    "details": "Negative line.",
                }
            ]
        )
        self.assertFalse(pr_review.validate_review_payload(neg_line)["valid"])

        neg_nit = _valid_payload(suppressed_nitpicks_count=-2)
        self.assertFalse(pr_review.validate_review_payload(neg_nit)["valid"])

    def test_match_codeowners_rules(self) -> None:
        repo_codeowners = (REPO_ROOT / ".github" / "CODEOWNERS").read_text(encoding="utf-8")
        repo_matches = pr_review.match_codeowners(
            [
                "README.md",
                ".github/workflows/ci.yml",
                "scripts/pr_review.py",
                ".devcontainer/Dockerfile",
            ],
            repo_codeowners,
        )
        self.assertEqual(
            [m["path"] for m in repo_matches],
            [".devcontainer/Dockerfile", ".github/workflows/ci.yml", "scripts/pr_review.py"],
        )

        custom = """\
# Comment line
* @default-owner
/docs/ @docs-team # inline comment
docs/public/
*.tf @infra-team
/app/**/secrets.yml @sec-team
"""
        matches = pr_review.match_codeowners(
            [
                "README.md",
                "docs/guide.md",
                "docs/public/index.md",
                "infra/main.tf",
                "app/prod/us/secrets.yml",
            ],
            custom,
        )
        by_path = {m["path"]: m["owners"] for m in matches}
        self.assertEqual(by_path["README.md"], ["@default-owner"])
        self.assertEqual(by_path["docs/guide.md"], ["@docs-team"])
        # Unowned override clears ownership
        self.assertNotIn("docs/public/index.md", by_path)
        self.assertEqual(by_path["infra/main.tf"], ["@infra-team"])
        self.assertEqual(by_path["app/prod/us/secrets.yml"], ["@sec-team"])

    def test_extract_release_labels_and_risk_signals(self) -> None:
        pr = _make_pr(
            title="feat(api)!: change response schema",
            labels=["enhancement", "semver:patch", "changelog:breaking"],
        )
        info = pr_review.extract_release_labels(pr)
        self.assertTrue(info["is_conventional_title"])
        self.assertEqual(info["conventional_type"], "feat")
        self.assertEqual(info["conventional_scope"], "api")
        self.assertTrue(info["conventional_breaking"])
        self.assertEqual(info["semver_labels"], ["semver:patch"])
        self.assertEqual(info["changelog_labels"], ["changelog:breaking"])

        sig_no_tests = pr_review.detect_risk_signals(
            [
                "scripts/foo.py",
                "db/migrate/001_init.sql",
                "infra/main.tf",
                ".github/workflows/ci.yml",
            ]
        )
        self.assertEqual(sig_no_tests["migrations"], ["db/migrate/001_init.sql"])
        self.assertEqual(sig_no_tests["infra"], ["infra/main.tf"])
        self.assertEqual(sig_no_tests["control_plane"], [".github/workflows/ci.yml"])
        self.assertTrue(sig_no_tests["source_without_tests"])

        sig_with_tests = pr_review.detect_risk_signals(
            ["scripts/foo.py", "scripts/tests/test_foo.py"]
        )
        self.assertFalse(sig_with_tests["source_without_tests"])

    def test_evaluate_pr_eligibility(self) -> None:
        pr = _make_pr(head_sha="sha1111111")
        ok = pr_review.evaluate_pr_eligibility(pr, repo="mhoofman/feenky", comments=[])
        self.assertTrue(ok["eligible"])
        self.assertIsNone(ok["existing_comment_id"])

        closed = pr_review.evaluate_pr_eligibility(_make_pr(state="closed"), repo="mhoofman/feenky")
        self.assertFalse(closed["eligible"])

        fork = pr_review.evaluate_pr_eligibility(
            _make_pr(head_repo="stranger/feenky"), repo="mhoofman/feenky"
        )
        self.assertFalse(fork["eligible"])
        fork_allowed = pr_review.evaluate_pr_eligibility(
            _make_pr(head_repo="stranger/feenky"), repo="mhoofman/feenky", allow_forks=True
        )
        self.assertTrue(fork_allowed["eligible"])

        dep = pr_review.evaluate_pr_eligibility(
            _make_pr(author="dependabot[bot]", head_ref="dependabot/docker/foo"),
            repo="mhoofman/feenky",
        )
        self.assertFalse(dep["eligible"])

        draft = pr_review.evaluate_pr_eligibility(_make_pr(draft=True), repo="mhoofman/feenky")
        self.assertFalse(draft["eligible"])
        draft_ok = pr_review.evaluate_pr_eligibility(
            _make_pr(draft=True), repo="mhoofman/feenky", include_drafts=True
        )
        self.assertTrue(draft_ok["eligible"])

        comments = [
            {"id": 100, "body": "<!-- feenky:pr-review sha=sha1111111 -->\nAlready reviewed."}
        ]
        dup = pr_review.evaluate_pr_eligibility(pr, repo="mhoofman/feenky", comments=comments)
        self.assertFalse(dup["eligible"])
        self.assertEqual(dup["existing_comment_id"], 100)

        forced = pr_review.evaluate_pr_eligibility(
            pr, repo="mhoofman/feenky", comments=comments, force=True
        )
        self.assertTrue(forced["eligible"])
        self.assertEqual(forced["existing_comment_id"], 100)

    def test_sample_clean_and_risky_pr_scenarios(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / ".github").mkdir()
            (tmp / "AGENTS.md").write_text(
                "# Trusted Rules\nKeep helpers stdlib.\n", encoding="utf-8"
            )
            (tmp / ".github" / "CODEOWNERS").write_text(
                "/.github/ @mhoofman\n/db/ @mhoofman\n", encoding="utf-8"
            )

            # Clean PR scenario
            clean_prompt = pr_review.build_review_prompt(
                repo="mhoofman/feenky",
                repo_root=tmp,
                pr=_make_pr(title="fix: handle empty input", labels=["bug"]),
                changed_files=["scripts/helper.py", "scripts/tests/test_helper.py"],
                diff_stat="2 files changed, 20 insertions(+)",
                diff_text="+def helper():\n+    return []\n",
            )
            self.assertIn("Trusted Repository Document: AGENTS.md", clean_prompt)
            self.assertIn("Suppress formatting, style, naming, and linter nitpicks", clean_prompt)
            self.assertIn("Source changed without tests: no", clean_prompt)

            clean_md = pr_review.render_review_comment(
                _valid_payload(suppressed_nitpicks_count=3),
                head_sha="abcdef1234567",
                model_used="gemini-4-hydrogen",
            )
            self.assertIn("<!-- feenky:pr-review sha=abcdef1234567 -->", clean_md)
            self.assertIn("APPROVE (advisory)", clean_md)
            self.assertNotIn("### Blockers", clean_md)
            self.assertNotIn("### Warnings", clean_md)
            self.assertIn("Suppressed nitpicks:** 3", clean_md)

            # Risky PR scenario with CODEOWNERS + migration + semver mismatch
            risky_payload = _valid_payload(
                verdict="REQUEST_CHANGES_ADVISORY",
                risk_level="high",
                summary="Breaking migration paired with semver:patch label.",
                findings=[
                    {
                        "severity": "suggestion",
                        "category": "policy",
                        "path": "scripts/helper.py",
                        "line": 0,
                        "title": "Minor simplification",
                        "details": "Consider reusing helper.",
                    },
                    {
                        "severity": "blocker",
                        "category": "migrations_infra",
                        "path": "db/migrate/001_drop.sql",
                        "line": 3,
                        "title": "Destructive DROP COLUMN",
                        "details": "Drops live column without backfill.",
                    },
                    {
                        "severity": "warning",
                        "category": "labels_release",
                        "path": "",
                        "line": 0,
                        "title": "semver:patch mismatch",
                        "details": "Breaking change requires semver:major.",
                    },
                ],
                codeowners_touched=["@mhoofman"],
                label_check={
                    "status": "mismatch",
                    "notes": "semver:patch conflicts with breaking change.",
                },
            )
            risky_md = pr_review.render_review_comment(
                risky_payload,
                head_sha="9999999abcdef",
                min_severity="warning",
                codeowners_matches=[{"path": "db/migrate/001_drop.sql", "owners": ["@mhoofman"]}],
            )
            self.assertIn("### Blockers", risky_md)
            self.assertIn("`db/migrate/001_drop.sql:3`", risky_md)
            self.assertIn("### Warnings", risky_md)
            self.assertNotIn("### Suggestions", risky_md)
            self.assertIn("CODEOWNERS touched:** `@mhoofman`", risky_md)
            self.assertIn("Release labels (mismatch):", risky_md)

    def test_cli_subcommands(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pr_file = tmp / "pr.json"
            comments_file = tmp / "comments.json"
            struct_file = tmp / "struct.json"
            out_json = tmp / "out.json"
            out_md = tmp / "out.md"
            gh_out = tmp / "gh.out"
            prompt_out = tmp / "prompt.txt"
            changed_file = tmp / "changed.txt"

            pr_file.write_text(json.dumps(_make_pr()), encoding="utf-8")
            comments_file.write_text(
                json.dumps([{"id": 55, "body": "<!-- feenky:pr-review sha=oldsha -->\nOld."}]),
                encoding="utf-8",
            )
            changed_file.write_text("scripts/pr_review.py\n", encoding="utf-8")

            rc1 = pr_review.main(
                [
                    "check-eligibility",
                    "--pr-json",
                    str(pr_file),
                    "--comments-json",
                    str(comments_file),
                    "--repo",
                    "mhoofman/feenky",
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(gh_out),
                ]
            )
            self.assertEqual(rc1, 0)
            elig = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(elig["eligible"])
            self.assertEqual(elig["existing_comment_id"], 55)
            self.assertIn("eligible=true\n", gh_out.read_text(encoding="utf-8"))

            rc2 = pr_review.main(
                [
                    "build-prompt",
                    "--repo",
                    "mhoofman/feenky",
                    "--repo-root",
                    str(REPO_ROOT),
                    "--pr-json",
                    str(pr_file),
                    "--changed-files-file",
                    str(changed_file),
                    "--output-file",
                    str(prompt_out),
                ]
            )
            self.assertEqual(rc2, 0)
            self.assertIn("Feenky Reviewer", prompt_out.read_text(encoding="utf-8"))

            struct_file.write_text(json.dumps(_valid_payload()), encoding="utf-8")
            rc3 = pr_review.main(
                [
                    "validate-and-render",
                    "--structured-json",
                    str(struct_file),
                    "--head-sha",
                    "abc1234567890",
                    "--comments-json",
                    str(comments_file),
                    "--changed-files-file",
                    str(changed_file),
                    "--repo-root",
                    str(REPO_ROOT),
                    "--output-file",
                    str(out_md),
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(gh_out),
                ]
            )
            self.assertEqual(rc3, 0)
            val = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(val["valid"])
            self.assertEqual(val["existing_comment_id"], 55)
            self.assertIn(
                "<!-- feenky:pr-review sha=abc1234567890 -->", out_md.read_text(encoding="utf-8")
            )


if __name__ == "__main__":
    unittest.main()
