from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import control_plane_gate as cpg  # noqa: E402
import dependabot_gate as gate  # noqa: E402


class TestControlPlaneGate(unittest.TestCase):
    def test_normalize_path(self) -> None:
        cases = [
            ("", ""),
            ("   ", ""),
            (".", ""),
            ("./", ""),
            ("././", ""),
            ("  ././src\\app.py  ", "src/app.py"),
            ("a\\b\\c.txt", "a/b/c.txt"),
            ("a//b/./c.py", "a/b/c.py"),
            ("a/b/../c.py", "a/c.py"),
            ("../etc/passwd", "../etc/passwd"),
            ("a/../../b", "../b"),
            ("/etc/passwd", "/etc/passwd"),
            ("///etc//passwd", "/etc/passwd"),
        ]
        for raw, expected in cases:
            with self.subTest(raw=raw):
                self.assertEqual(cpg.normalize_path(raw), expected)

    def test_is_traversal_path(self) -> None:
        disallowed = [
            "/",
            "/etc/passwd",
            "..",
            "../etc/passwd",
            "a/../b",
            "a/b/..",
        ]
        for path in disallowed:
            with self.subTest(path=path):
                self.assertTrue(cpg.is_traversal_path(path))

        allowed = [
            "",
            "Gemfile.lock",
            ".github/workflows/ci.yml",
            "a/b..c/file.txt",
            "foo/..bar",
            "src/...",
        ]
        for path in allowed:
            with self.subTest(path=path):
                self.assertFalse(cpg.is_traversal_path(path))

    def test_is_control_plane_path_prefixes_case_insensitive_and_nested(self) -> None:
        protected = [
            ".github/dependabot.yml",
            ".GITHUB/WORKFLOWS/CI.YML",
            ".GitHub/actions/run-agy/action.yml",
            ".github/a/b/c/script.py",
            ".gemini/settings.json",
            ".GEMINI/rules/policy.md",
            ".Gemini/deep/nested/file.toml",
            ".claude/config.json",
            ".CLAUDE/agents/helper.md",
            ".Claude/nested/dir/settings.json",
            ".cursor/rules.md",
            ".CURSOR/rules/safety.mdc",
            ".Cursor/a/b/c.txt",
            ".codex/config.toml",
            ".CODEX/nested/config.yaml",
            ".Codex/instructions.md",
        ]
        for path in protected:
            with self.subTest(path=path):
                self.assertTrue(cpg.is_control_plane_path(path))

        non_protected = [
            ".github_notes/file.md",
            ".gemini-backup/settings.json",
            ".claude_local/config.json",
            ".cursorignore",
            ".codexrc",
            "src/app.py",
            "services/api/go.mod",
            "docs/.github/note.md",
        ]
        for path in non_protected:
            with self.subTest(path=path):
                self.assertFalse(cpg.is_control_plane_path(path))

    def test_is_control_plane_path_filenames_case_insensitive_and_nested(self) -> None:
        protected = [
            "agents.md",
            "AGENTS.md",
            "AgEnTs.Md",
            "sub/dir/AGENTS.md",
            "claude.md",
            "CLAUDE.MD",
            "a/b/c/Claude.MD",
            "gemini.md",
            "GEMINI.md",
            "docs/gemini.md",
            "copilot.md",
            "COPILOT.md",
            "nested/CoPiLoT.Md",
        ]
        for path in protected:
            with self.subTest(path=path):
                self.assertTrue(cpg.is_control_plane_path(path))

        non_protected = [
            "README.md",
            "my_agents.md",
            "agents.md.bak",
            "docs/claude_notes.md",
            "src/copilot.py",
            "gemini.txt",
        ]
        for path in non_protected:
            with self.subTest(path=path):
                self.assertFalse(cpg.is_control_plane_path(path))

    def test_dependabot_gate_reexports_symbols(self) -> None:
        self.assertIs(gate.CONTROL_PLANE_PREFIXES, cpg.CONTROL_PLANE_PREFIXES)
        self.assertIs(gate.CONTROL_PLANE_FILENAMES, cpg.CONTROL_PLANE_FILENAMES)
        self.assertIs(gate.normalize_path, cpg.normalize_path)
        self.assertIs(gate.is_traversal_path, cpg.is_traversal_path)
        self.assertIs(gate.is_control_plane_path, cpg.is_control_plane_path)


if __name__ == "__main__":
    unittest.main()
