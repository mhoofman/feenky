---
description: "Project conventions, verification commands, git/PR rules, CI security controls, and release policy for Feenky."
---

# Feenky — Agent Guidelines

Feenky (`mhoofman/feenky`) is a reusable, stack-agnostic GitHub Actions automation repository providing Dependabot PR review/remediation workflows and the headless Antigravity CLI (`agy`) composite action. All helpers under `scripts/` are zero-dependency Python 3 stdlib modules with `unittest` coverage under `scripts/tests/`.

## Local Verification

Run relevant checks locally before pushing or opening a PR:

- **Full local CI:** `make ci` (runs `test`, `validate`, and `lint` via @Makefile)
- **Unit tests:** `make test` (`python3 -m unittest discover -s scripts/tests -v`)
- **Validation:** `make validate` (runs @scripts/validate_repo.py for workflow/action YAML, third-party action SHA pinning, git-index executable modes on shebang scripts, JSON schemas, `bash -n`, and the `run-agy` structured JSON extractor smoke test)
- **Linting:** `make lint` (`ruff check scripts/` configured via @pyproject.toml, `shellcheck .devcontainer/post-create.sh`, and `actionlint` ignoring the known upstream `job.workflow_repository`/`job.workflow_sha` false positive)
- **Formatting:** `make format` (`ruff format scripts/`)

## CI Security Controls

- @.github/workflows/ci.yml runs:
  - `test`: Python stdlib unit test suite (`make test`).
  - `validate`: YAML/JSON syntax checks, third-party action SHA pinning, git-index executable modes on shebang scripts (`EXE001` guard), `bash -n` on workflow and action scripts, and the `run-agy` structured JSON extractor smoke test (`make validate`).
  - `lint`: `ruff`, `shellcheck`, and `actionlint` (`make lint`).
  - `scan_secrets`: `gitleaks/gitleaks-action` on commit diffs (free on personal accounts; no `GITLEAKS_LICENSE` required).
  - `scan_iac`: `aquasecurity/trivy-action` (`scan-type: config`, `severity: CRITICAL,HIGH`) against Dockerfiles and config; inline `# trivy:ignore:<ID>` annotations are reserved for documented intentional exceptions.
- **Action pinning:** Third-party GitHub Actions in `.github/workflows/*.yml` must be pinned to full 40-character commit SHAs with a trailing `# vX.Y.Z` comment. Self-references to `mhoofman/feenky/actions/run-agy@v1` remain on the major tag.
- **Least privilege:** Every workflow must declare minimal `permissions:` blocks and non-`main` `concurrency:` cancellation where appropriate.

## Git, PRs & GitHub Workflows

- **Prefer `gh` CLI** (authenticated via `GH_TOKEN`) for GitHub PR, Actions, and release operations.
- **Keep `main` history linear:** Merge PRs via squash (`gh pr merge --squash`).
- **Use Conventional Commit titles:** Prefix commits/PRs with `feat:`, `fix:`, `security:`, `perf:`, `refactor:`, `revert:`, `deps:`, `docs:`, `ci:`, `build:`, `test:`, `style:`, or `chore:` (append `!:` for breaking changes) so `release-please` classifies bumps and changelog sections accurately.
- **Ask before destructive or release-affecting actions:** Confirm before rewriting git history, force-pushing, pushing `v*` release tags, or moving the floating `v1` tag.
- **Zero-dependency Python:** Keep `scripts/` strictly Python 3 standard library only (no third-party pip packages) so caller runners require no pip installs.
- **Executable script git modes (`EXE001`):** Because devcontainer / bind-mounted checkouts use `core.filemode=false`, `chmod +x` alone makes local `ruff check` pass while leaving newly added `#!/usr/bin/env python3` files under `scripts/` staged as `100644` (failing `EXE001` on Linux CI). Always stage new executable scripts with `git add --chmod=+x scripts/<file>.py` (or fix tracked ones with `git update-index --chmod=+x scripts/<file>.py`) and confirm `100755` via `git ls-files --stage` and `make validate`.
- **Protect the control plane:** Never weaken immutable control-plane path protections (`scripts/control_plane_gate.py`, `scripts/dependabot_gate.py`) or read-only `agy` working-tree checks (`actions/run-agy/action.yml`).
- **Dependabot triage:** Grouping rules live in @.github/dependabot.yml (weekly `github-actions` at `/` and `docker` at `/.devcontainer`). Sensitive paths requiring explicit human review are listed in @.github/CODEOWNERS.

## Releases & Tagging

- **`release-please` automation:** @.github/workflows/release-please.yml (configured via @release-please-config.json and @.release-please-manifest.json) maintains a Release PR that updates @VERSION and @CHANGELOG.md from Conventional Commits. Merging the Release PR creates the `vX.Y.Z` tag and GitHub Release.
- **Floating major tag (`v1`):** Stable `vX.Y.Z` releases automatically advance the corresponding floating major tag (`vN`, e.g., `v1`). Prereleases containing `-` (e.g., `v1.1.0-rc.1`) never move floating major tags.
- **Manual version override:** Add a `Release-As: X.Y.Z` footer to a commit when you need to override the computed SemVer bump.
- **Escalation labels:** `dependabot:needs-human`, `security:needs-human`.
- **Secrets:** Never commit secrets, API keys, or GitHub App private keys.
