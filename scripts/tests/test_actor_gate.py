import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import actor_gate  # noqa: E402


class TestActorGate(unittest.TestCase):
    def test_normalize_login(self) -> None:
        self.assertEqual(actor_gate.normalize_login("  @MHooFman "), "mhoofman")
        self.assertEqual(actor_gate.normalize_login(None), "")
        self.assertEqual(actor_gate.normalize_login(""), "")

    def test_allows_listed_actor_and_owner_fallback(self) -> None:
        res = actor_gate.evaluate_actor("@MHooFman", allowed_actors=["mhoofman"])
        self.assertTrue(res["allowed"])
        self.assertEqual(res["actor"], "mhoofman")
        self.assertEqual(res["reasons"], [])

        fallback = actor_gate.evaluate_actor("mhoofman", repo_owner="MHoofman")
        self.assertTrue(fallback["allowed"])
        self.assertEqual(fallback["mode"], "actor")

    def test_denies_unauthorized_actor_and_fails_closed(self) -> None:
        ext = actor_gate.evaluate_actor("stranger", repo_owner="mhoofman")
        self.assertFalse(ext["allowed"])
        self.assertIn("not in allowed actors", ext["reasons"][0])

        empty_actor = actor_gate.evaluate_actor("", repo_owner="mhoofman")
        self.assertFalse(empty_actor["allowed"])
        self.assertIn("Missing or empty", empty_actor["reasons"][0])

        no_allowlist = actor_gate.evaluate_actor("mhoofman")
        self.assertFalse(no_allowlist["allowed"])
        self.assertIn("fail-closed", no_allowlist["reasons"][0])

    def test_bot_handling(self) -> None:
        dep_bot = actor_gate.evaluate_actor(
            "dependabot[bot]", allowed_actors=["dependabot[bot]"]
        )
        self.assertFalse(dep_bot["allowed"])
        self.assertIn("Bot actor", dep_bot["reasons"][0])

        typed_bot = actor_gate.evaluate_actor(
            "feenky-app", actor_type="Bot", allowed_actors=["feenky-app"]
        )
        self.assertFalse(typed_bot["allowed"])

        allowed_bot = actor_gate.evaluate_actor(
            "feenky[bot]",
            actor_type="Bot",
            allowed_actors=["feenky[bot]"],
            allow_bots=True,
        )
        self.assertTrue(allowed_bot["allowed"])

        unlisted_bot = actor_gate.evaluate_actor(
            "other[bot]",
            actor_type="Bot",
            allowed_actors=["feenky[bot]"],
            allow_bots=True,
        )
        self.assertFalse(unlisted_bot["allowed"])
        self.assertIn("not in allowed actors", unlisted_bot["reasons"][0])

    def test_author_association_checks(self) -> None:
        owner = actor_gate.evaluate_actor(
            "mhoofman", repo_owner="mhoofman", author_association="OWNER"
        )
        self.assertTrue(owner["allowed"])

        collab = actor_gate.evaluate_actor(
            "trusted",
            allowed_actors=["trusted"],
            author_association="COLLABORATOR",
        )
        self.assertTrue(collab["allowed"])

        for assoc in ("NONE", "CONTRIBUTOR", "FIRST_TIME_CONTRIBUTOR"):
            res = actor_gate.evaluate_actor(
                "mhoofman", repo_owner="mhoofman", author_association=assoc
            )
            self.assertFalse(res["allowed"])
            self.assertIn("Author association", res["reasons"][0])

        custom = actor_gate.evaluate_actor(
            "mhoofman",
            repo_owner="mhoofman",
            author_association="MEMBER",
            allowed_associations=["OWNER"],
        )
        self.assertFalse(custom["allowed"])

    def test_evaluate_label_event(self) -> None:
        events = [
            {
                "event": "labeled",
                "label": {"name": "feenky:approved"},
                "actor": {"login": "mhoofman", "type": "User"},
            }
        ]
        ok = actor_gate.evaluate_label_event(
            events, required_label="feenky:approved", repo_owner="mhoofman"
        )
        self.assertTrue(ok["allowed"])
        self.assertEqual(ok["mode"], "label-event")
        self.assertEqual(ok["label"], "feenky:approved")

        bad_actor = [
            {
                "event": "labeled",
                "label": {"name": "feenky:approved"},
                "actor": {"login": "attacker", "type": "User"},
            }
        ]
        denied = actor_gate.evaluate_label_event(
            bad_actor,
            required_label="feenky:approved",
            repo_owner="mhoofman",
            repo_visibility="public",
        )
        self.assertFalse(denied["allowed"])
        self.assertEqual(denied["repo_visibility"], "public")

        missing = actor_gate.evaluate_label_event(
            [], required_label="feenky:approved", repo_owner="mhoofman"
        )
        self.assertFalse(missing["allowed"])
        self.assertIn("No 'labeled' event", missing["reasons"][0])

        missing_label = actor_gate.evaluate_label_event(
            events, required_label="", repo_owner="mhoofman"
        )
        self.assertFalse(missing_label["allowed"])

        removed = [
            *events,
            {
                "event": "unlabeled",
                "label": {"name": "feenky:approved"},
                "actor": {"login": "mhoofman", "type": "User"},
            },
        ]
        res_removed = actor_gate.evaluate_label_event(
            removed, required_label="feenky:approved", repo_owner="mhoofman"
        )
        self.assertFalse(res_removed["allowed"])
        self.assertIn("subsequently removed", res_removed["reasons"][0])

        relabeled = [
            *removed,
            {
                "event": "labeled",
                "label": {"name": "feenky:approved"},
                "actor": {"login": "mhoofman", "type": "User"},
            },
        ]
        res_relabeled = actor_gate.evaluate_label_event(
            relabeled, required_label="feenky:approved", repo_owner="mhoofman"
        )
        self.assertTrue(res_relabeled["allowed"])

    def test_cli_actor_and_label_event_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            out_json = tmp / "actor.json"
            gh_out = tmp / "gh_output.txt"
            rc = actor_gate.main(
                [
                    "--actor",
                    "stranger",
                    "--allowed-actor",
                    "mhoofman,alice",
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(gh_out),
                ]
            )
            self.assertEqual(rc, 0)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertFalse(parsed["allowed"])
            gh_text = gh_out.read_text(encoding="utf-8")
            self.assertIn("allowed=false\n", gh_text)
            self.assertIn("actor=stranger\n", gh_text)

            events_file = tmp / "events.json"
            events_file.write_text(
                json.dumps(
                    [
                        {
                            "event": "labeled",
                            "label": {"name": "feenky:approved"},
                            "actor": {"login": "alice", "type": "User"},
                        }
                    ]
                ),
                encoding="utf-8",
            )
            label_out = tmp / "label.json"
            label_gh = tmp / "label_gh.txt"
            rc2 = actor_gate.main(
                [
                    "--events-json",
                    str(events_file),
                    "--required-label",
                    "feenky:approved",
                    "--allowed-actor",
                    "mhoofman,alice",
                    "--output-json",
                    str(label_out),
                    "--github-output",
                    str(label_gh),
                ]
            )
            self.assertEqual(rc2, 0)
            self.assertTrue(json.loads(label_out.read_text(encoding="utf-8"))["allowed"])
            self.assertIn("allowed=true\n", label_gh.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
