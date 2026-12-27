# Feenky

Reusable, stack-agnostic GitHub Actions automation for Dependabot PR review, red-CI remediation, sibling PR cleanup, and headless [Antigravity CLI (`agy`)](https://antigravity.google) execution.

## Design

- **Repository CI is the source of truth** for builds, linters, security scans, and tests. Feenky does not duplicate language toolchains or app test secrets.
- **Universal supply-chain gate (`scripts/dependabot_gate.py`)** enforces immutable control-plane protections (`.github/**`, `.gemini/**`, `.claude/**`, `.cursor/**`, `.codex/**`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `COPILOT.md`), configurable semver gating (`patch` | `minor` | `llm`), and dynamic manifest/lockfile diff-scope bounding during remediation.
- **Project nuance comes from repo docs** — `AGENTS.md`, `CLAUDE.md`, `.github/dependabot-policy.md`, and an optional `policy_file` input are injected into prompts alongside read-only `read_file` access during green-CI safety review (enforced clean working tree).
- **Zero-dependency Python 3 helpers** under `scripts/` (stdlib only, unit-tested in this repo via `python3 -m unittest discover -s scripts/tests -v`).

## Usage

### 1. Prerequisites

- Install the **Feenky** GitHub App on the target repository (needs `Contents`, `Pull requests`, `Issues`, and `Workflows` write, plus `Vulnerability alerts` read).
- Configure repository secrets:
  - `GEMINI_API_KEY` — Google AI Studio API key for headless `agy`.
  - `APP_PRIVATE_KEY` — GitHub App private key.
- Configure repository variables (optional defaults; can also be passed as `with:` inputs):
  - `APP_CLIENT_ID` — GitHub App client ID (required if not passed via `with.app_client_id`).
  - `AGENT_DRY_RUN` — `"true"` (default) or `"false"`.
  - `AUTO_MERGE_SEMVER` — `"patch"`, `"minor"` (default), or `"llm"`.
  - `MAX_REMEDIATION_ATTEMPTS` — `"1"` (default).
  - `RELEASE_LABEL` — `"auto-release:patch"` (default; set `"none"` to disable). Applied only when `agy` returns `release_impact: "patch"`.
  - `GEMINI_MODEL` — `"gemini-4-hydrogen"` (default).
  - `AWS_NOTIFY_ROLE_ARN`, `SNS_TOPIC_ARN`, `AWS_REGION` (`us-east-1` default) — optional AWS OIDC SNS notifications.

### 2. Add Caller Workflow

Create `.github/workflows/dependabot-agent.yml` in the target repository:

```yaml
name: Dependabot Agent

on:
  workflow_run:
    workflows: ["CI"]
    types: [completed]
    branches:
      - "dependabot/**"
  workflow_dispatch:
    inputs:
      pr_number:
        description: "Open Dependabot PR number to evaluate"
        type: number
        required: true
      dry_run:
        description: "Override AGENT_DRY_RUN repo variable (blank uses repo var)"
        type: choice
        options: ["", "true", "false"]
        default: ""
      auto_merge_semver:
        description: "Override AUTO_MERGE_SEMVER repo variable (blank uses repo var or minor)"
        type: choice
        options: ["", "patch", "minor", "llm"]
        default: ""

jobs:
  agent:
    permissions:
      contents: read
      actions: read
      checks: read
      issues: read
      pull-requests: read
      id-token: write
    uses: mhoofman/feenky/.github/workflows/dependabot-agent.yml@v1
    with:
      pr_number: ${{ format('{0}', inputs.pr_number || '') }}
      dry_run: ${{ inputs.dry_run || '' }}
      auto_merge_semver: ${{ inputs.auto_merge_semver || '' }}
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      APP_PRIVATE_KEY: ${{ secrets.APP_PRIVATE_KEY }}
```

### 3. Standalone `run-agy` Action

You can also invoke the headless Antigravity CLI composite action directly:

```yaml
- uses: mhoofman/feenky/actions/run-agy@v1
  with:
    prompt-file: prompt.txt
    allow-edits: "false"
    json-schema-file: schema.json
    gemini-api-key: ${{ secrets.GEMINI_API_KEY }}
```

## Development

```bash
make ci        # Run full local CI (test, validate, lint)
make test      # Python stdlib unit tests
make validate  # Workflow/action YAML, JSON schemas, bash -n, extractor smoke test
make lint      # ruff, shellcheck, and actionlint
```

## License

MIT — see [LICENSE](LICENSE).
