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

import ci_autofix  # noqa: E402


def _make_pr(
    number: int = 12,
    *,
    state: str = "open",
    head_repo: str | None = "mhoofman/feenky",
    head_ref: str = "feat/cool",
    head_sha: str = "abc1234567890",
    base_ref: str = "main",
    author: str = "mhoofman",
    labels: list[str] | None = None,
) -> dict:
    return {
        "number": number,
        "title": "feat: cool change",
        "state": state,
        "html_url": f"https://github.com/mhoofman/feenky/pull/{number}",
        "user": {"login": author},
        "head": {
            "ref": head_ref,
            "sha": head_sha,
            "repo": {"full_name": head_repo} if head_repo is not None else None,
        },
        "base": {"ref": base_ref},
        "labels": [{"name": name} for name in (["feenky:autofix"] if labels is None else labels)],
    }


def _authorized_events(
    label: str = "feenky:autofix", login: str = "mhoofman", actor_type: str = "User"
) -> list[dict]:
    return [
        {
            "event": "labeled",
            "label": {"name": label},
            "actor": {"login": login, "type": actor_type},
        }
    ]


class TestCiAutofix(unittest.TestCase):
    def test_count_autofix_attempts_across_markers(self) -> None:
        comments = [
            {"body": "<!-- feenky:ci-autofix-attempt sha=111 -->\nAttempt 1"},
            {"body": "<!-- feenky:fix-ci-attempt sha=222 -->\nAttempt 2"},
            {"body": "<!-- feenky:builder-followup kind=ci sha=333 -->\nAttempt 3"},
            {"body": "Unrelated comment"},
        ]
        self.assertEqual(ci_autofix.count_autofix_attempts(comments), 3)

    def test_evaluate_eligibility_happy_path(self) -> None:
        res = ci_autofix.evaluate_eligibility(
            pr=_make_pr(),
            checks={"state": "failure", "failed_checks": ["lint (failure)"]},
            comments=[],
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
            expected_head_sha="abc1234567890",
            max_attempts=1,
        )
        self.assertEqual(res["action"], "autofix")
        self.assertEqual(res["attempts"], 0)
        self.assertEqual(res["failed_checks"], ["lint (failure)"])

    def test_evaluate_eligibility_label_and_actor_gates(self) -> None:
        failed = {"state": "failure", "failed_checks": ["lint (failure)"]}

        # Missing opt-in label
        no_label = ci_autofix.evaluate_eligibility(
            pr=_make_pr(labels=[]),
            checks=failed,
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(no_label["action"], "skip")
        self.assertIn("feenky:autofix", no_label["reason"])

        # Missing label events (fail-closed)
        no_events = ci_autofix.evaluate_eligibility(
            pr=_make_pr(),
            checks=failed,
            issue_events=[],
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(no_events["action"], "skip")

        # Unauthorized actor applied label
        unauth = ci_autofix.evaluate_eligibility(
            pr=_make_pr(),
            checks=failed,
            issue_events=_authorized_events(login="stranger"),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(unauth["action"], "skip")
        self.assertIn("not authorized", unauth["reason"])

        # Bot actor applied label
        bot = ci_autofix.evaluate_eligibility(
            pr=_make_pr(),
            checks=failed,
            issue_events=_authorized_events(login="some[bot]", actor_type="Bot"),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(bot["action"], "skip")

        # Label applied then removed
        removed = ci_autofix.evaluate_eligibility(
            pr=_make_pr(),
            checks=failed,
            issue_events=[
                *_authorized_events(),
                {
                    "event": "unlabeled",
                    "label": {"name": "feenky:autofix"},
                    "actor": {"login": "mhoofman", "type": "User"},
                },
            ],
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(removed["action"], "skip")

    def test_evaluate_eligibility_safety_guards_and_bounds(self) -> None:
        failed = {"state": "failure", "failed_checks": ["test (failure)"]}

        # External fork
        fork = ci_autofix.evaluate_eligibility(
            pr=_make_pr(head_repo="forker/feenky"),
            checks=failed,
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(fork["action"], "skip")

        # Dependabot PR
        dep = ci_autofix.evaluate_eligibility(
            pr=_make_pr(author="dependabot[bot]", head_ref="dependabot/github_actions/foo"),
            checks=failed,
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(dep["action"], "skip")

        # Stale head SHA
        stale = ci_autofix.evaluate_eligibility(
            pr=_make_pr(head_sha="newsha"),
            checks=failed,
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
            expected_head_sha="oldsha",
        )
        self.assertEqual(stale["action"], "skip")

        # Escalation label respected by default, overridable with flag
        esc_pr = _make_pr(labels=["feenky:autofix", "needs-human"])
        esc_skip = ci_autofix.evaluate_eligibility(
            pr=esc_pr,
            checks=failed,
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
        )
        self.assertEqual(esc_skip["action"], "skip")
        esc_override = ci_autofix.evaluate_eligibility(
            pr=esc_pr,
            checks=failed,
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
            ignore_escalation_labels=True,
        )
        self.assertEqual(esc_override["action"], "autofix")

        # Non-failing checks skipped
        for state in ("success", "pending", "missing"):
            r = ci_autofix.evaluate_eligibility(
                pr=_make_pr(),
                checks={"state": state},
                issue_events=_authorized_events(),
                repo="mhoofman/feenky",
                repo_owner="mhoofman",
            )
            self.assertEqual(r["action"], "skip")

        # Max attempts exhausted -> escalate
        exhausted = ci_autofix.evaluate_eligibility(
            pr=_make_pr(),
            checks=failed,
            comments=[{"body": "<!-- feenky:ci-autofix-attempt sha=111 -->\nTried."}],
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
            max_attempts=1,
        )
        self.assertEqual(exhausted["action"], "escalate")
        self.assertIn("limit: 1", exhausted["reason"])

        # max_attempts <= 0 disables remediation
        disabled = ci_autofix.evaluate_eligibility(
            pr=_make_pr(),
            checks=failed,
            issue_events=_authorized_events(),
            repo="mhoofman/feenky",
            repo_owner="mhoofman",
            max_attempts=0,
        )
        self.assertEqual(disabled["action"], "skip")

    def test_prompt_and_comment_renderers(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            (tmp / "AGENTS.md").write_text("# Agents\nKeep stdlib only.\n", encoding="utf-8")
            prompt = ci_autofix.build_autofix_prompt(
                repo="mhoofman/feenky",
                repo_root=tmp,
                pr=_make_pr(),
                diff_stat="1 file changed",
                diff_text="+bad_syntax(",
                failed_checks="lint (failure)",
                ci_log="E501 line too long",
            )
            self.assertIn("Trusted Repository Document: AGENTS.md", prompt)
            self.assertIn("NEVER modify protected control-plane files", prompt)
            self.assertIn("UNTRUSTED", prompt)
            self.assertIn("E501 line too long", prompt)

        applied = ci_autofix.render_autofix_comment(
            new_sha="deadbeef1234",
            changed_files=["scripts/helper.py"],
            attempt_number=1,
            max_attempts=2,
            model_used="gemini-4-hydrogen",
            agent_summary="Fixed ruff formatting.",
            run_url="https://github.com/mhoofman/feenky/actions/runs/1",
        )
        self.assertIn("<!-- feenky:ci-autofix-attempt sha=deadbeef1234 -->", applied)
        self.assertIn("`deadbee`", applied)
        self.assertIn("attempt `1/2`", applied)
        self.assertIn("- `scripts/helper.py`", applied)

        escalated = ci_autofix.render_escalation_comment(
            reason="Control-plane gate rejected change.",
            run_url="https://github.com/mhoofman/feenky/actions/runs/2",
        )
        self.assertIn("needs-human", escalated)
        self.assertIn("Control-plane gate rejected change.", escalated)

    def test_cli_subcommands(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            pr_file = tmp / "pr.json"
            checks_file = tmp / "checks.json"
            events_file = tmp / "events.json"
            out_json = tmp / "decision.json"
            gh_out = tmp / "gh.out"
            prompt_out = tmp / "prompt.txt"
            comment_out = tmp / "comment.md"
            changed_file = tmp / "changed.txt"

            pr_file.write_text(json.dumps(_make_pr()), encoding="utf-8")
            checks_file.write_text(
                json.dumps({"state": "failure", "failed_checks": ["lint (failure)"]}),
                encoding="utf-8",
            )
            events_file.write_text(json.dumps(_authorized_events()), encoding="utf-8")
            changed_file.write_text("scripts/foo.py\n", encoding="utf-8")

            rc1 = ci_autofix.main(
                [
                    "evaluate",
                    "--pr-json",
                    str(pr_file),
                    "--checks-json",
                    str(checks_file),
                    "--events-json",
                    str(events_file),
                    "--repo",
                    "mhoofman/feenky",
                    "--repo-owner",
                    "mhoofman",
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(gh_out),
                ]
            )
            self.assertEqual(rc1, 0)
            self.assertEqual(json.loads(out_json.read_text(encoding="utf-8"))["action"], "autofix")
            self.assertIn("action=autofix\n", gh_out.read_text(encoding="utf-8"))

            rc2 = ci_autofix.main(
                [
                    "build-prompt",
                    "--repo",
                    "mhoofman/feenky",
                    "--repo-root",
                    str(REPO_ROOT),
                    "--pr-json",
                    str(pr_file),
                    "--failed-checks",
                    "lint (failure)",
                    "--output-file",
                    str(prompt_out),
                ]
            )
            self.assertEqual(rc2, 0)
            self.assertIn("Feenky CI Autofix", prompt_out.read_text(encoding="utf-8"))

            rc3 = ci_autofix.main(
                [
                    "render-comment",
                    "--kind",
                    "applied",
                    "--new-sha",
                    "1234567890",
                    "--changed-files-file",
                    str(changed_file),
                    "--attempt-number",
                    "1",
                    "--max-attempts",
                    "1",
                    "--output-file",
                    str(comment_out),
                ]
            )
            self.assertEqual(rc3, 0)
            self.assertIn(
                "<!-- feenky:ci-autofix-attempt sha=1234567890 -->",
                comment_out.read_text(encoding="utf-8"),
            )


if __name__ == "__main__":
    unittest.main()
