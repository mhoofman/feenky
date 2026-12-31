import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import validate_repo  # noqa: E402

HAS_YAML = importlib.util.find_spec("yaml") is not None


class TestValidateRepoPinning(unittest.TestCase):
    def test_check_action_ref_allows_valid_40_char_sha(self) -> None:
        sha_lower = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        sha_upper = sha_lower.upper()
        self.assertIsNone(validate_repo.check_action_ref(f"actions/checkout@{sha_lower}"))
        self.assertIsNone(validate_repo.check_action_ref(f"actions/checkout@{sha_upper}"))
        self.assertIsNone(
            validate_repo.check_action_ref(f"github/codeql-action/init@{sha_lower}")
        )

    def test_check_action_ref_allows_local_and_self_references(self) -> None:
        self.assertIsNone(validate_repo.check_action_ref("./actions/run-agy"))
        self.assertIsNone(validate_repo.check_action_ref("./.github/workflows/ci.yml"))
        self.assertIsNone(
            validate_repo.check_action_ref("mhoofman/feenky/actions/run-agy@v1")
        )
        self.assertIsNone(
            validate_repo.check_action_ref(
                "mhoofman/feenky/.github/workflows/scout-agent.yml@v1"
            )
        )

    def test_check_action_ref_rejects_unpinned_and_malformed_refs(self) -> None:
        bad_refs = [
            "actions/checkout@v4",
            "actions/checkout@main",
            "actions/checkout@3d3c42e",
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b",
            "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1a",
            "actions/checkout@zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz",
            "actions/checkout",
            "checkout@3d3c42e5aac5ba805825da76410c181273ba90b1",
            "./../other/action",
            "mhoofman/feenky/../other/action@v1",
            "",
            None,
        ]
        for ref in bad_refs:
            with self.subTest(ref=ref):
                self.assertIsNotNone(validate_repo.check_action_ref(ref))

    def test_find_unpinned_actions_inspects_workflows_and_composite_actions(self) -> None:
        valid_sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        workflow = {
            "jobs": {
                "reusable_ok": {
                    "uses": "mhoofman/feenky/.github/workflows/scout-agent.yml@v1",
                },
                "reusable_bad": {
                    "uses": "third-party/repo/.github/workflows/ci.yml@v2",
                },
                "build": {
                    "steps": [
                        {"name": "Checkout", "uses": f"actions/checkout@{valid_sha}"},
                        {"name": "Local", "uses": "./actions/run-agy"},
                        {"name": "Bad step", "uses": "actions/setup-python@v5"},
                    ]
                },
            }
        }
        violations = validate_repo.find_unpinned_actions(workflow, ".github/workflows/test.yml")
        self.assertEqual(len(violations), 2)
        self.assertIn(".github/workflows/test.yml / reusable_bad", violations[0])
        self.assertIn("third-party/repo/.github/workflows/ci.yml@v2", violations[0])
        self.assertIn(".github/workflows/test.yml / build / Bad step", violations[1])
        self.assertIn("actions/setup-python@v5", violations[1])

        composite = {
            "runs": {
                "using": "composite",
                "steps": [
                    {"name": "Run agy", "uses": "mhoofman/feenky/actions/run-agy@v1"},
                    {"uses": "actions/cache@v4"},
                ],
            }
        }
        action_violations = validate_repo.find_unpinned_actions(
            composite, "actions/demo/action.yml"
        )
        self.assertEqual(len(action_violations), 1)
        self.assertIn("actions/demo/action.yml / step #2", action_violations[0])
        self.assertIn("actions/cache@v4", action_violations[0])

    @unittest.skipUnless(HAS_YAML, "PyYAML is required to test validate_action_pinning()")
    def test_validate_action_pinning_on_disk_files(self) -> None:
        valid_sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            wf_dir = root / ".github/workflows"
            act_dir = root / "actions/demo"
            wf_dir.mkdir(parents=True)
            act_dir.mkdir(parents=True)

            (wf_dir / "ok.yml").write_text(
                f"jobs:\n  test:\n    steps:\n      - uses: actions/checkout@{valid_sha}\n",
                encoding="utf-8",
            )
            (act_dir / "action.yml").write_text(
                "runs:\n  using: composite\n  steps:\n    - uses: ./actions/run-agy\n",
                encoding="utf-8",
            )
            validate_repo.validate_action_pinning(root)

            (wf_dir / "bad.yml").write_text(
                "jobs:\n  test:\n    uses: some-org/some-repo/.github/workflows/ci.yml@v1\n",
                encoding="utf-8",
            )
            with self.assertRaises(SystemExit) as ctx:
                validate_repo.validate_action_pinning(root)
            self.assertIn(".github/workflows/bad.yml / test", str(ctx.exception))


class TestValidateRepoScriptModes(unittest.TestCase):
    def test_find_non_executable_shebang_scripts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            scripts_dir = root / "scripts"
            scripts_dir.mkdir()
            (scripts_dir / "exec_ok.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            (scripts_dir / "exec_bad.py").write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            (scripts_dir / "lib.py").write_text("print('no shebang')\n", encoding="utf-8")

            entries = [
                ("100755", "scripts/exec_ok.py"),
                ("100644", "scripts/exec_bad.py"),
                ("100644", "scripts/lib.py"),
                ("100644", "scripts/missing.py"),
            ]
            violations = validate_repo.find_non_executable_shebang_scripts(entries, root)
            self.assertEqual(
                violations,
                ["scripts/exec_bad.py (git index mode 100644, expected 100755)"],
            )

    def test_validate_script_executables_detects_non_exec_with_filemode_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            scripts_dir = root / "scripts"
            scripts_dir.mkdir()
            script = scripts_dir / "tool.py"
            script.write_text("#!/usr/bin/env python3\n", encoding="utf-8")

            subprocess.run(["git", "init", "-q", str(root)], check=True)
            subprocess.run(
                ["git", "-C", str(root), "config", "core.filemode", "false"],
                check=True,
            )
            subprocess.run(["git", "-C", str(root), "add", "scripts/tool.py"], check=True)

            with self.assertRaises(SystemExit) as ctx:
                validate_repo.validate_script_executables(root)
            msg = str(ctx.exception)
            self.assertIn("scripts/tool.py", msg)
            self.assertIn("git update-index --chmod=+x scripts/tool.py", msg)

            subprocess.run(
                ["git", "-C", str(root), "update-index", "--chmod=+x", "scripts/tool.py"],
                check=True,
            )
            validate_repo.validate_script_executables(root)


if __name__ == "__main__":
    unittest.main()
