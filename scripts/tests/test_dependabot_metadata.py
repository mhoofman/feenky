from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import dependabot_metadata as meta  # noqa: E402


class TestDependabotMetadata(unittest.TestCase):
    def test_single_dependency_major_bump(self) -> None:
        pr = {
            "title": "Bump cypress from 15.15.0 to 16.7.0",
            "body": "Bumps cypress from 15.15.0 to 16.7.0.",
            "head": {"ref": "dependabot/npm_and_yarn/cypress-16.7.0"},
            "labels": [{"name": "dependencies"}, {"name": "javascript"}],
        }
        commit_message = """\
Bump cypress from 15.15.0 to 16.7.0

Bumps [cypress](https://github.com/cypress-io/cypress) from 15.15.0 to 16.7.0.

---
updated-dependencies:
- dependency-name: cypress
  dependency-version: 16.7.0
  dependency-type: direct:development
  update-type: version-update:semver-major
...

Signed-off-by: dependabot[bot] <support@github.com>
"""
        result = meta.parse(pr=pr, commit_message=commit_message)

        self.assertEqual(result["package_ecosystem"], "npm_and_yarn")
        self.assertEqual(result["dependency_names"], "cypress")
        self.assertEqual(result["dependency_group"], "")
        self.assertEqual(result["update_type"], "version-update:semver-major")
        self.assertTrue(result["has_major"])
        self.assertNotIn("touches_kamal", result)
        self.assertFalse(result["is_security_update"])
        self.assertEqual(result["needs_human_label"], "dependabot:needs-human")
        self.assertEqual(
            result["dependencies"][0],
            {
                "name": "cypress",
                "prev_version": "15.15.0",
                "new_version": "16.7.0",
                "update_type": "version-update:semver-major",
                "dependency_type": "direct:development",
                "dependency_group": "",
            },
        )

    def test_grouped_patch_bump(self) -> None:
        pr = {
            "title": "Bump opentelemetry-exporter-otlp-metrics from 0.15.1 to 0.15.2 in the opentelemetry group",
            "body": "Bumps the opentelemetry group with 1 update.",
            "head": {"ref": "dependabot/bundler/opentelemetry-daabcc80fd"},
            "labels": [{"name": "dependencies"}, {"name": "ruby"}],
        }
        commit_message = """\
Bump opentelemetry-exporter-otlp-metrics

Bumps the opentelemetry group with 1 update.

Updates `opentelemetry-exporter-otlp-metrics` from 0.15.1 to 0.15.2

---
updated-dependencies:
- dependency-name: opentelemetry-exporter-otlp-metrics
  dependency-version: 0.15.2
  dependency-type: direct:production
  update-type: version-update:semver-patch
  dependency-group: opentelemetry
...
"""
        result = meta.parse(pr=pr, commit_message=commit_message)

        self.assertEqual(result["package_ecosystem"], "bundler")
        self.assertEqual(
            result["dependency_names"], "opentelemetry-exporter-otlp-metrics"
        )
        self.assertEqual(result["dependency_group"], "opentelemetry")
        self.assertEqual(result["update_type"], "version-update:semver-patch")
        self.assertFalse(result["has_major"])
        self.assertFalse(result["is_security_update"])
        self.assertNotIn("touches_kamal", result)

    def test_mixed_group_flags_major_even_if_yaml_says_patch(self) -> None:
        pr = {
            "title": "Bump the bundler-security group",
            "body": "",
            "head": {"ref": "dependabot/bundler/bundler-security-abc123"},
            "labels": [],
        }
        commit_message = """\
Bump bundler-security

Updates `rack` from 3.1.0 to 3.1.1
Updates `nokogiri` from 1.16.0 to 2.0.0

---
updated-dependencies:
- dependency-name: rack
  dependency-version: 3.1.1
  dependency-type: indirect
  update-type: version-update:semver-patch
  dependency-group: bundler-security
- dependency-name: nokogiri
  dependency-version: 2.0.0
  dependency-type: direct:production
  update-type: version-update:semver-patch
  dependency-group: bundler-security
...
"""
        result = meta.parse(pr=pr, commit_message=commit_message)

        self.assertTrue(result["has_major"])
        self.assertEqual(result["update_type"], "version-update:semver-major")
        self.assertTrue(result["is_security_update"])
        self.assertEqual(result["needs_human_label"], "security:needs-human")

    def test_quoted_and_scoped_yaml_dependencies(self) -> None:
        pr = {
            "title": "Bump @scope/pkg from 1.2.3 to 1.3.0",
            "body": "",
            "head": {"ref": "dependabot/npm_and_yarn/scope-pkg-1.3.0"},
            "labels": [],
        }
        commit_message = """\
Bump @scope/pkg from 1.2.3 to 1.3.0

Bumps [@scope/pkg](https://example.com) from 1.2.3 to 1.3.0.

---
updated-dependencies:
- dependency-name: "@scope/pkg"
  dependency-version: '1.3.0'
  dependency-type: "direct:production"
  update-type: 'version-update:semver-minor'
...
"""
        result = meta.parse(pr=pr, commit_message=commit_message)

        self.assertEqual(result["dependency_names"], "@scope/pkg")
        self.assertEqual(result["update_type"], "version-update:semver-minor")
        self.assertEqual(result["dependencies"][0]["new_version"], "1.3.0")
        self.assertEqual(
            result["dependencies"][0]["dependency_type"], "direct:production"
        )

    def test_alerts_remediation_attempts_maintainer_changes_and_github_output(
        self,
    ) -> None:
        pr = {
            "title": "Update foo requirement from ~> 1.0 to ~> 1.1",
            "body": "Maintainer changes detected for foo.",
            "head": {"ref": "dependabot/pip/foo-1.1"},
            "labels": [{"name": "dependencies"}],
        }
        commit_message = """\
Update foo requirement from ~> 1.0 to ~> 1.1

---
updated-dependencies:
- dependency-name: foo
  dependency-version: 1.1
  dependency-type: direct:production
...
"""
        alerts = [
            {
                "state": "open",
                "dependency": {"package": {"name": "Foo"}},
                "security_advisory": {
                    "ghsa_id": "GHSA-1111-2222-3333",
                    "cvss": {"score": 7.5},
                },
            },
            {
                "state": "fixed",
                "dependency": {"package": {"name": "foo"}},
                "security_advisory": {
                    "ghsa_id": "GHSA-0000-0000-0000",
                    "cvss": {"score": 9.9},
                },
            },
            {
                "state": "open",
                "dependency": {"package": {"name": "other"}},
                "security_advisory": {
                    "ghsa_id": "GHSA-9999-8888-7777",
                    "cvss": {"score": 9.8},
                },
            },
        ]
        comments = [
            {"body": "ordinary comment"},
            {"body": f"{meta.REMEDIATION_MARKER}\nAttempt 1"},
        ]

        result = meta.parse(
            pr=pr,
            commit_message=commit_message,
            alerts=alerts,
            comments=comments,
        )

        self.assertEqual(result["alert_state"], "open")
        self.assertEqual(result["ghsa_ids"], "GHSA-1111-2222-3333")
        self.assertEqual(result["max_cvss"], 7.5)
        self.assertTrue(result["is_security_update"])
        self.assertEqual(result["needs_human_label"], "security:needs-human")
        self.assertTrue(result["maintainer_changes"])
        self.assertEqual(result["remediation_attempts"], 1)
        self.assertEqual(result["update_type"], "version-update:semver-minor")

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "github_output"
            meta.write_github_output(out_path, result)
            content = out_path.read_text(encoding="utf-8")
            self.assertIn("has_major=false\n", content)
            self.assertIn("maintainer_changes=true\n", content)
            self.assertIn("is_security_update=true\n", content)
            self.assertNotIn("touches_kamal", content)
            self.assertNotIn("True", content)
            self.assertNotIn("False", content)

    def test_cli_outputs_json_and_github_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pr_path = Path(tmp) / "pr.json"
            msg_path = Path(tmp) / "msg.txt"
            out_json = Path(tmp) / "meta.json"
            out_gh = Path(tmp) / "gh.out"

            pr_path.write_text(
                json.dumps(
                    {
                        "title": "Bump actions/checkout from 4.1.0 to 4.2.0",
                        "body": "",
                        "head": {"ref": "dependabot/github_actions/actions/checkout-4.2.0"},
                        "labels": [],
                    }
                ),
                encoding="utf-8",
            )
            msg_path.write_text(
                "Bump actions/checkout from 4.1.0 to 4.2.0\n\n---\n"
                "updated-dependencies:\n"
                "- dependency-name: actions/checkout\n"
                "  dependency-version: 4.2.0\n"
                "  update-type: version-update:semver-minor\n...\n",
                encoding="utf-8",
            )

            rc = meta.main(
                [
                    "--pr-json",
                    str(pr_path),
                    "--commit-message-file",
                    str(msg_path),
                    "--output-json",
                    str(out_json),
                    "--github-output",
                    str(out_gh),
                ]
            )
            self.assertEqual(rc, 0)
            parsed = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(parsed["package_ecosystem"], "github_actions")
            self.assertIn("has_major=false\n", out_gh.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
