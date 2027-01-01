from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import chatops_parser  # noqa: E402


class TestChatOpsParser(unittest.TestCase):
    def test_supported_commands_and_case_insensitivity(self) -> None:
        plan = chatops_parser.parse_comment("@Feenky PLAN focus on tests", is_pull_request=False)
        self.assertTrue(plan["matched"])
        self.assertTrue(plan["valid"])
        self.assertEqual(plan["command"], "plan")
        self.assertEqual(plan["args"], "focus on tests")
        self.assertEqual(plan["reason"], "")

        impl = chatops_parser.parse_comment(
            "Looks good.\n\n@feenky implement   keep it minimal\n",
            is_pull_request=False,
        )
        self.assertTrue(impl["valid"])
        self.assertEqual(impl["command"], "implement")
        self.assertEqual(impl["args"], "keep it minimal")

        fix_ci = chatops_parser.parse_comment("@FEENKY fix-ci", is_pull_request=True)
        self.assertTrue(fix_ci["valid"])
        self.assertEqual(fix_ci["command"], "fix-ci")
        self.assertEqual(fix_ci["args"], "")

        review = chatops_parser.parse_comment("@feenky review focus on security", is_pull_request=True)
        self.assertTrue(review["valid"])
        self.assertEqual(review["command"], "review")
        self.assertEqual(review["args"], "focus on security")

    def test_ignores_code_fences_and_blockquotes(self) -> None:
        body = """\
> @feenky implement

```markdown
@feenky implement
```

~~~text
@feenky fix-ci
~~~

Just mentioning `@feenky plan` inline should not trigger.
"""
        res = chatops_parser.parse_comment(body, is_pull_request=False)
        self.assertFalse(res["matched"])
        self.assertFalse(res["valid"])
        self.assertEqual(res["reason"], "No @feenky command found")

        body_with_real = body + "\n@feenky plan\n"
        res2 = chatops_parser.parse_comment(body_with_real, is_pull_request=False)
        self.assertTrue(res2["matched"])
        self.assertTrue(res2["valid"])
        self.assertEqual(res2["command"], "plan")

    def test_empty_and_unknown_commands(self) -> None:
        empty = chatops_parser.parse_comment("@feenky", is_pull_request=False)
        self.assertTrue(empty["matched"])
        self.assertFalse(empty["valid"])
        self.assertEqual(empty["command"], "")
        self.assertIn("Supported commands: plan, implement, fix-ci, review.", empty["reason"])

        unknown = chatops_parser.parse_comment("@feenky deploy prod", is_pull_request=False)
        self.assertTrue(unknown["matched"])
        self.assertFalse(unknown["valid"])
        self.assertEqual(unknown["command"], "deploy")
        self.assertEqual(unknown["args"], "prod")
        self.assertIn("Unsupported command 'deploy'", unknown["reason"])

    def test_context_enforcement_issue_vs_pr(self) -> None:
        plan_on_pr = chatops_parser.parse_comment("@feenky plan", is_pull_request=True)
        self.assertTrue(plan_on_pr["matched"])
        self.assertFalse(plan_on_pr["valid"])
        self.assertEqual(
            plan_on_pr["reason"], "@feenky plan can only be run on issues, not pull requests."
        )

        impl_on_pr = chatops_parser.parse_comment("@feenky implement", is_pull_request=True)
        self.assertFalse(impl_on_pr["valid"])
        self.assertEqual(
            impl_on_pr["reason"],
            "@feenky implement can only be run on issues, not pull requests.",
        )

        fix_on_issue = chatops_parser.parse_comment("@feenky fix-ci", is_pull_request=False)
        self.assertFalse(fix_on_issue["valid"])
        self.assertEqual(
            fix_on_issue["reason"],
            "@feenky fix-ci can only be run on pull requests.",
        )

        review_on_issue = chatops_parser.parse_comment("@feenky review", is_pull_request=False)
        self.assertFalse(review_on_issue["valid"])
        self.assertEqual(
            review_on_issue["reason"],
            "@feenky review can only be run on pull requests.",
        )

    def test_args_truncated_and_cli_outputs(self) -> None:
        long_args = "x" * 1500
        res = chatops_parser.parse_comment(f"@feenky plan {long_args}", is_pull_request=False)
        self.assertEqual(len(res["args"]), 1000)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            body_file = tmp / "comment.txt"
            out_json = tmp / "parse.json"
            gh_out = tmp / "gh_out.txt"
            body_file.write_text("@feenky fix-ci lint only\n", encoding="utf-8")

            rc = chatops_parser.main(
                [
                    "--body-file",
                    str(body_file),
                    "--is-pull-request",
                    "true",
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(gh_out),
                ]
            )
            self.assertEqual(rc, 0)
            payload = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertTrue(payload["valid"])
            self.assertEqual(payload["command"], "fix-ci")
            self.assertEqual(payload["args"], "lint only")

            gh_text = gh_out.read_text(encoding="utf-8")
            self.assertIn("matched=true\n", gh_text)
            self.assertIn("valid=true\n", gh_text)
            self.assertIn("command=fix-ci\n", gh_text)
            self.assertIn("lint only\n", gh_text)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc2 = chatops_parser.main(["--body", "hello world"])
            self.assertEqual(rc2, 0)
            self.assertFalse(json.loads(buf.getvalue())["matched"])


if __name__ == "__main__":
    unittest.main()
