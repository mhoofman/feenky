# Security Policy

Feenky (`mhoofman/feenky`) is a public personal open-source repository maintained by `@mhoofman`.

## Reporting Vulnerabilities

- Report vulnerabilities privately via [GitHub Security Advisories](https://github.com/mhoofman/feenky/security/advisories/new) or directly to `@mhoofman`.
- Do **not** open public issues or pull requests for active vulnerabilities, bypasses, or leaked credentials.
- When automated workflows encounter changes touching sensitive paths listed in [`.github/CODEOWNERS`](.github/CODEOWNERS) or issues requiring manual judgment, apply `security:needs-human` (or `dependabot:needs-human`).

## Supply-Chain & Control-Plane Guarantees

- **Immutable control-plane gate:** [`scripts/control_plane_gate.py`](scripts/control_plane_gate.py) (re-exported by [`scripts/dependabot_gate.py`](scripts/dependabot_gate.py)) blocks automated edits to `.github/**`, agent configuration directories, and instruction files (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `COPILOT.md`).
- **SHA-pinned third-party actions:** Workflows pin third-party GitHub Actions to full commit SHAs with version comments and run with minimal `permissions:`.
- **Read-only review enforcement:** [`actions/run-agy/action.yml`](actions/run-agy/action.yml) verifies a clean git working tree after read-only (`allow-edits: "false"`) runs.

## Automated CI Security Controls

- **Unit tests & validation ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)):** Python stdlib unit tests, YAML/JSON syntax validation, `bash -n` syntax checks, and `run-agy` structured output extractor smoke tests.
- **Secret scanning (`scan_secrets`):** Gitleaks commit-diff scanning on PRs and pushes to `main`.
- **Container & IaC scanning (`scan_iac`):** Trivy config scanning (`CRITICAL`, `HIGH`) against Dockerfiles and repository configuration.

## Secrets

- Never commit secrets, `GEMINI_API_KEY` values, or GitHub App private keys. Rotate any exposed credential immediately.
