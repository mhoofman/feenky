from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import dependabot_gate as gate  # noqa: E402


class TestDependabotGate(unittest.TestCase):
    def setUp(self) -> None:
        self.base_meta = {
            "package_ecosystem": "bundler",
            "update_type": "version-update:semver-patch",
            "has_major": False,
            "remediation_attempts": 0,
            "dependencies": [],
        }

    def test_unmodified_merge_allows_diverse_ecosystems_without_allowlist(self) -> None:
        files = [
            "Gemfile.lock",
            "services/api/go.mod",
            "services/api/go.sum",
            "frontend/package-lock.json",
            "infra/prod/versions.tf",
            "Dockerfile",
            "crates/worker/Cargo.lock",
            "python/uv.lock",
        ]
        result = gate.evaluate(
            mode="merge",
            metadata=self.base_meta,
            changed_files=files,
            non_dependabot_commits=0,
        )
        self.assertTrue(result["passed"])
        self.assertEqual(result["reasons"], [])

    def test_auto_merge_semver_modes(self) -> None:
        minor_meta = {
            **self.base_meta,
            "update_type": "version-update:semver-minor",
            "has_major": False,
        }
        major_meta = {
            **self.base_meta,
            "update_type": "version-update:semver-major",
            "has_major": True,
        }

        # minor (default): allows minor, blocks major
        self.assertTrue(
            gate.evaluate("merge", minor_meta, ["go.mod"], auto_merge_semver="minor")[
                "passed"
            ]
        )
        res_major = gate.evaluate(
            "merge", major_meta, ["go.mod"], auto_merge_semver="minor"
        )
        self.assertFalse(res_major["passed"])
        self.assertTrue(any("major" in r for r in res_major["reasons"]))

        # patch: blocks both minor and major, allows patch
        self.assertTrue(
            gate.evaluate(
                "merge", self.base_meta, ["go.mod"], auto_merge_semver="patch"
            )["passed"]
        )
        self.assertFalse(
            gate.evaluate("merge", minor_meta, ["go.mod"], auto_merge_semver="patch")[
                "passed"
            ]
        )
        self.assertFalse(
            gate.evaluate("merge", major_meta, ["go.mod"], auto_merge_semver="patch")[
                "passed"
            ]
        )

        # llm: allows major through deterministic gate
        self.assertTrue(
            gate.evaluate("merge", major_meta, ["go.mod"], auto_merge_semver="llm")[
                "passed"
            ]
        )

    def test_control_plane_denylist(self) -> None:
        protected = [
            ".github/actions/run-agy/action.yml",
            ".github/scripts/dependabot_gate.py",
            ".github/schemas/dependabot-review.schema.json",
            ".github/dependabot.yml",
            ".gemini/settings.json",
            ".claude/config.json",
            ".cursor/rules.md",
            ".codex/config.toml",
            "AGENTS.md",
            "CLAUDE.md",
            "sub/dir/AGENTS.md",
            "docs/gemini.md",
            "COPILOT.md",
        ]
        for path in protected:
            result = gate.evaluate(
                mode="merge",
                metadata={**self.base_meta, "package_ecosystem": "github_actions"},
                changed_files=[path],
                non_dependabot_commits=0,
            )
            self.assertFalse(result["passed"], f"Expected {path} to be denied")
            self.assertTrue(
                any("control-plane" in r for r in result["reasons"]),
                result["reasons"],
            )

    def test_github_actions_workflow_exception(self) -> None:
        gha_meta = {**self.base_meta, "package_ecosystem": "github_actions"}

        ok = gate.evaluate(
            mode="merge",
            metadata=gha_meta,
            changed_files=[".github/workflows/ci.yml", ".github/workflows/deploy.yaml"],
            non_dependabot_commits=0,
        )
        self.assertTrue(ok["passed"])

        # Denied in remediation mode
        rem = gate.evaluate(
            mode="remediation",
            metadata=gha_meta,
            changed_files=[".github/workflows/ci.yml"],
            original_files=[".github/workflows/ci.yml"],
        )
        self.assertFalse(rem["passed"])

        # Denied outside github_actions ecosystem
        wrong_eco = gate.evaluate(
            mode="merge",
            metadata=self.base_meta,
            changed_files=[".github/workflows/ci.yml"],
        )
        self.assertFalse(wrong_eco["passed"])

        # Denied with non-dependabot commits
        non_dep = gate.evaluate(
            mode="merge",
            metadata=gha_meta,
            changed_files=[".github/workflows/ci.yml"],
            non_dependabot_commits=1,
        )
        self.assertFalse(non_dep["passed"])

        # Denied after remediation attempts
        after_rem = gate.evaluate(
            mode="merge",
            metadata={**gha_meta, "remediation_attempts": 1},
            changed_files=[".github/workflows/ci.yml"],
        )
        self.assertFalse(after_rem["passed"])

    def test_remediation_dynamic_scope(self) -> None:
        # Root Ruby/JS companion files allowed when Gemfile.lock originally touched
        ok = gate.evaluate(
            mode="remediation",
            metadata=self.base_meta,
            changed_files=[
                "Gemfile",
                "Gemfile.lock",
                "package-lock.json",
                "config/importmap.rb",
                "vendor/javascript/sortablejs.js",
            ],
            original_files=["Gemfile.lock"],
        )
        self.assertTrue(ok["passed"], ok["reasons"])

        # Subdirectory scope allowed for same-dir companions, denied for sibling dir
        sub_ok = gate.evaluate(
            mode="remediation",
            metadata={**self.base_meta, "package_ecosystem": "npm_and_yarn"},
            changed_files=["web/package.json", "web/package-lock.json"],
            original_files=["web/package-lock.json"],
        )
        self.assertTrue(sub_ok["passed"], sub_ok["reasons"])

        sub_bad = gate.evaluate(
            mode="remediation",
            metadata={**self.base_meta, "package_ecosystem": "npm_and_yarn"},
            changed_files=["web/package-lock.json", "api/package-lock.json"],
            original_files=["web/package-lock.json"],
        )
        self.assertFalse(sub_bad["passed"])
        self.assertTrue(any("api/package-lock.json" in r for r in sub_bad["reasons"]))

        # App code, tests, configs denied
        bad = gate.evaluate(
            mode="remediation",
            metadata=self.base_meta,
            changed_files=["Gemfile.lock", "app/models/user.rb", "spec/user_spec.rb"],
            original_files=["Gemfile.lock"],
        )
        self.assertFalse(bad["passed"])
        self.assertTrue(any("app/models/user.rb" in r for r in bad["reasons"]))
        self.assertTrue(any("spec/user_spec.rb" in r for r in bad["reasons"]))

    def test_remediation_without_original_files_restricts_to_root(self) -> None:
        root_ok = gate.evaluate(
            mode="remediation",
            metadata=self.base_meta,
            changed_files=["Gemfile.lock"],
            original_files=None,
        )
        self.assertTrue(root_ok["passed"])

        sub_bad = gate.evaluate(
            mode="remediation",
            metadata=self.base_meta,
            changed_files=["nested/Gemfile.lock"],
            original_files=[],
        )
        self.assertFalse(sub_bad["passed"])

    def test_post_remediation_merge_enforces_universal_patterns(self) -> None:
        ok = gate.evaluate(
            mode="merge",
            metadata={**self.base_meta, "remediation_attempts": 1},
            changed_files=["Gemfile", "Gemfile.lock", "vendor/javascript/foo.js"],
            original_files=["Gemfile.lock"],
            non_dependabot_commits=1,
        )
        self.assertTrue(ok["passed"], ok["reasons"])

        bad = gate.evaluate(
            mode="merge",
            metadata={**self.base_meta, "remediation_attempts": 1},
            changed_files=["Gemfile.lock", "src/main.py"],
            original_files=["Gemfile.lock"],
            non_dependabot_commits=1,
        )
        self.assertFalse(bad["passed"])
        self.assertTrue(any("src/main.py" in r for r in bad["reasons"]))

    def test_empty_files_invalid_mode_and_path_traversal(self) -> None:
        self.assertFalse(gate.evaluate("merge", self.base_meta, [])["passed"])
        self.assertFalse(gate.evaluate("bogus", self.base_meta, ["Gemfile"])["passed"])
        self.assertFalse(
            gate.evaluate("merge", self.base_meta, ["Gemfile"], auto_merge_semver="all")[
                "passed"
            ]
        )
        self.assertFalse(
            gate.evaluate("merge", self.base_meta, ["../etc/passwd"])["passed"]
        )

    def test_cli_exits_zero_on_gate_failure_and_writes_lowercase_bool(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            meta_path = Path(tmp) / "meta.json"
            files_path = Path(tmp) / "files.txt"
            out_json = Path(tmp) / "gate.json"
            out_gh = Path(tmp) / "gh.out"

            meta_path.write_text(
                json.dumps({**self.base_meta, "has_major": True}), encoding="utf-8"
            )
            files_path.write_text("Gemfile.lock\n", encoding="utf-8")

            rc = gate.main(
                [
                    "--mode",
                    "merge",
                    "--metadata-json",
                    str(meta_path),
                    "--changed-files-file",
                    str(files_path),
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(out_gh),
                ]
            )
            self.assertEqual(rc, 0)
            result = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertFalse(result["passed"])
            self.assertIn("passed=false\n", out_gh.read_text(encoding="utf-8"))

    def test_squash_merge_gate_and_repo_json_extraction(self) -> None:
        self.assertIs(gate.extract_allow_squash_merge({"allow_squash_merge": True}), True)
        self.assertIs(gate.extract_allow_squash_merge({"allow_squash_merge": False}), False)
        self.assertIsNone(gate.extract_allow_squash_merge({"allow_squash_merge": None}))
        self.assertIs(
            gate.extract_allow_squash_merge(
                {"data": {"repository": {"squashMergeAllowed": True}}}
            ),
            True,
        )
        self.assertIs(
            gate.extract_allow_squash_merge(
                {"data": {"repository": {"squashMergeAllowed": False}}}
            ),
            False,
        )
        self.assertIs(gate.extract_allow_squash_merge({"squashMergeAllowed": True}), True)
        self.assertIsNone(gate.extract_allow_squash_merge({}))
        self.assertIsNone(gate.extract_allow_squash_merge(None))

        ok = gate.evaluate(
            mode="merge",
            metadata=self.base_meta,
            changed_files=["Gemfile.lock"],
            allow_squash_merge=True,
            require_squash_merge=True,
        )
        self.assertTrue(ok["passed"], ok["reasons"])

        disabled = gate.evaluate(
            mode="merge",
            metadata=self.base_meta,
            changed_files=["Gemfile.lock"],
            allow_squash_merge=False,
            require_squash_merge=True,
        )
        self.assertFalse(disabled["passed"])
        self.assertTrue(any("allow_squash_merge=false" in r for r in disabled["reasons"]))

        unavailable = gate.evaluate(
            mode="merge",
            metadata=self.base_meta,
            changed_files=["Gemfile.lock"],
            allow_squash_merge=None,
            require_squash_merge=True,
        )
        self.assertFalse(unavailable["passed"])
        self.assertTrue(
            any("allow_squash_merge unavailable" in r for r in unavailable["reasons"])
        )

        # Remediation mode ignores require_squash_merge.
        remediation = gate.evaluate(
            mode="remediation",
            metadata=self.base_meta,
            changed_files=["Gemfile.lock"],
            original_files=["Gemfile.lock"],
            allow_squash_merge=False,
            require_squash_merge=True,
        )
        self.assertTrue(remediation["passed"], remediation["reasons"])

    def test_cli_repo_json_squash_merge_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            meta_path = tmp_dir / "meta.json"
            files_path = tmp_dir / "files.txt"
            meta_path.write_text(json.dumps(self.base_meta), encoding="utf-8")
            files_path.write_text("Gemfile.lock\n", encoding="utf-8")

            cases = [
                ("rest_enabled", {"allow_squash_merge": True}, True),
                ("rest_disabled", {"allow_squash_merge": False}, False),
                (
                    "graphql_enabled",
                    {"data": {"repository": {"squashMergeAllowed": True}}},
                    True,
                ),
            ]
            for name, payload, expected in cases:
                with self.subTest(case=name):
                    repo_path = tmp_dir / f"{name}.json"
                    out_json = tmp_dir / f"{name}.out.json"
                    repo_path.write_text(json.dumps(payload), encoding="utf-8")
                    rc = gate.main(
                        [
                            "--mode",
                            "merge",
                            "--metadata-json",
                            str(meta_path),
                            "--changed-files-file",
                            str(files_path),
                            "--repo-json",
                            str(repo_path),
                            "--output-json",
                            str(out_json),
                        ]
                    )
                    self.assertEqual(rc, 0)
                    result = json.loads(out_json.read_text(encoding="utf-8"))
                    self.assertIs(result["passed"], expected)

            # Malformed or missing repo JSON fails closed and still exits 0.
            malformed = tmp_dir / "malformed.json"
            malformed.write_text("{bad", encoding="utf-8")
            for name, repo_path in [
                ("malformed", malformed),
                ("missing", tmp_dir / "missing.json"),
            ]:
                with self.subTest(case=name):
                    out_json = tmp_dir / f"{name}.out.json"
                    rc = gate.main(
                        [
                            "--mode",
                            "merge",
                            "--metadata-json",
                            str(meta_path),
                            "--changed-files-file",
                            str(files_path),
                            "--repo-json",
                            str(repo_path),
                            "--output-json",
                            str(out_json),
                        ]
                    )
                    self.assertEqual(rc, 0)
                    result = json.loads(out_json.read_text(encoding="utf-8"))
                    self.assertFalse(result["passed"])
                    self.assertTrue(
                        any(
                            "allow_squash_merge unavailable" in r
                            for r in result["reasons"]
                        )
                    )


if __name__ == "__main__":
    unittest.main()
