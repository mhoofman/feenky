# Feenky

`@mhoofman`'s multi-hat autonomous developer and maintainer platform, built on reusable GitHub Actions workflows, zero-dependency Python 3 stdlib guardrails, and headless [Antigravity CLI (`agy`)](https://antigravity.google) execution.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full charter, hat model, autonomy tiers, `ROADMAP.md` compass format, and standard label taxonomy.

## Design

- **Repository CI is the source of truth** for builds, linters, security scans, and tests. Feenky inherits each target repo's `AGENTS.md`, `CODEOWNERS`, `SECURITY.md`, and `ROADMAP.md` without duplicating language toolchains or app secrets.
- **Autonomy tiers keep risk explicit:**
  - **Tier 0 (Observe & Advise):** Read-only plans, proposals, reviews, and digests (`allow-edits: "false"`).
  - **Tier 1 (Propose & Iterate):** Branch-scoped PRs and bounded fixes; humans merge.
  - **Tier 2 (Act & Merge):** Automated merges/actions only behind deterministic gates and green repo CI (currently the Dependabot Agent).
- **Shared deterministic Python 3 stdlib gates** under `scripts/` (zero external dependencies, unit-tested under `scripts/tests/`):
  - `scripts/control_plane_gate.py` — immutable control-plane path protection (`.github/**`, `.gemini/**`, `.claude/**`, `.cursor/**`, `.codex/**`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `COPILOT.md`).
  - `scripts/actor_gate.py` — fail-closed actor and label-event authorization for public repos and ChatOps.
  - `scripts/wip_gate.py` — WIP caps for open `feenky:proposal` issues and open non-Dependabot Feenky PRs.
  - `scripts/dependabot_gate.py` — Dependabot semver gating and dynamic manifest/lockfile diff-scope bounding.
- **Project nuance comes from repo docs** — `AGENTS.md`, `CLAUDE.md`, `.github/dependabot-policy.md`, and an optional `policy_file` input are injected into prompts alongside read-only `read_file` access during green-CI safety review (enforced clean working tree).

## Usage

### 1. Prerequisites

- Install the **Feenky** GitHub App on the target repository (needs `Contents`, `Pull requests`, `Issues`, and `Workflows` write, plus `Vulnerability alerts` read).
- Enable **Allow squash merging** (`allow_squash_merge: true`) in the target repository settings (required by `dependabot-agent.yml` and recommended for `release-please`).
- Configure repository secrets:
  - `GEMINI_API_KEY` — Google AI Studio API key for headless `agy`.
  - `APP_PRIVATE_KEY` — GitHub App private key.
- Configure repository variables (optional defaults; can also be passed as `with:` inputs):
  - `APP_CLIENT_ID` — GitHub App client ID (required if not passed via `with.app_client_id`).
  - `AGENT_DRY_RUN` — `"true"` (default) or `"false"`.
  - `BUILDER_DRY_RUN` — `"true"` (default) or `"false"` for the Builder hat.
  - `BUILDER_MAX_OPEN_PRS` — `"1"` (default) WIP cap for open non-Dependabot Feenky PRs.
  - `BUILDER_MAX_FOLLOWUP_ATTEMPTS` — `"2"` (default) bounded retry cap for Builder/ChatOps follow-ups.
  - `CHATOPS_DRY_RUN` — optional override for `@feenky` ChatOps (falls back to `BUILDER_DRY_RUN`, then `"true"`).
  - `PR_REVIEW_DRY_RUN` — `"true"` (default) or `"false"` for the Tier 0 PR Reviewer hat.
  - `CI_AUTOFIX_DRY_RUN` — optional override for opt-in CI Autofix (falls back to `AGENT_DRY_RUN`, then `"true"`).
  - `CI_AUTOFIX_MAX_ATTEMPTS` — optional override for opt-in CI Autofix retry cap (falls back to `MAX_REMEDIATION_ATTEMPTS`, then `"1"`).
  - `FEENKY_ALLOWED_ACTORS` — optional comma-separated GitHub logins authorized to trigger/approve Builder and `@feenky` ChatOps runs (defaults to repository owner).
  - `FLEET_REPOS` — optional comma-separated `owner/repo` list for Weekly Fleet Patrol (default: `mhoofman/feenky,mhoofman/playtubes,mhoofman/live_timing`).
  - `FLEET_PATROL_DRY_RUN` — `"false"` (default on `schedule`) or `"true"` to skip AWS SNS delivery on scheduled Fleet Patrol runs.
  - `FLEET_PATROL_SEND_WHEN_CLEAN` — `"true"` (default) or `"false"` to skip SNS delivery when every scanned repo is clear.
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

### 3. Scout Hat (Scheduled Read-Only Audits)

Create `.github/workflows/scout-agent.yml` in a target repository to run biweekly Tier 0 audits (short-circuited by `scripts/wip_gate.py` when open `feenky:proposal` issues reach the cap):

```yaml
name: Feenky Scout

on:
  schedule:
    - cron: "0 13 1,15 * *"
  workflow_dispatch:
    inputs:
      dry_run:
        type: choice
        options: ["", "true", "false"]
        default: "true"
      focus:
        type: choice
        options: ["auto", "research", "process", "feature"]
        default: "auto"

jobs:
  scout:
    permissions:
      contents: read
      issues: write
      id-token: write
    uses: mhoofman/feenky/.github/workflows/scout-agent.yml@v1
    with:
      dry_run: ${{ inputs.dry_run || '' }}
      focus: ${{ inputs.focus || 'auto' }}
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      APP_PRIVATE_KEY: ${{ secrets.APP_PRIVATE_KEY }}
```

### 4. Builder Hat (Approved Issues → PRs)

Create `.github/workflows/implement.yml` in a target repository to run the Tier 1 Builder priority loop (PR review feedback / red CI → `feenky:ready` → WIP-capped `feenky:approved` issues, protected by `control_plane_gate.py` and `actor_gate.py`):

```yaml
name: Feenky Builder

on:
  schedule:
    - cron: "0 14 * * 1"
  issues:
    types: [labeled]
  pull_request_review:
    types: [submitted]
  workflow_run:
    workflows: ["CI"]
    types: [completed]
    branches:
      - "feenky/**"
  workflow_dispatch:
    inputs:
      issue_number:
        type: string
        required: false
        default: ""
      pr_number:
        type: string
        required: false
        default: ""
      dry_run:
        description: "Override BUILDER_DRY_RUN repo variable ('true' or 'false'; blank uses repo var or 'true')"
        type: string
        required: false
        default: ""

permissions:
  contents: read

jobs:
  builder:
    permissions:
      contents: read
      actions: read
      checks: read
      issues: read
      pull-requests: read
      id-token: write
    uses: mhoofman/feenky/.github/workflows/implement-agent.yml@v1
    with:
      issue_number: ${{ inputs.issue_number || '' }}
      pr_number: ${{ inputs.pr_number || '' }}
      dry_run: ${{ inputs.dry_run || '' }}
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      APP_PRIVATE_KEY: ${{ secrets.APP_PRIVATE_KEY }}
```

### 5. `@feenky` ChatOps Dispatcher

Create `.github/workflows/chatops.yml` in a target repository to handle authorized `@feenky plan` (Tier 0 read-only), `@feenky implement` (Tier 1 issue → PR), `@feenky fix-ci` (Tier 1 bounded PR CI fix), and `@feenky review` (Tier 0 read-only PR review) comments:

```yaml
name: Feenky ChatOps

on:
  issue_comment:
    types: [created]

permissions:
  contents: read

jobs:
  chatops:
    permissions:
      contents: read
      actions: read
      checks: read
      issues: write
      pull-requests: write
      id-token: write
    uses: mhoofman/feenky/.github/workflows/chatops-agent.yml@v1
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      APP_PRIVATE_KEY: ${{ secrets.APP_PRIVATE_KEY }}
```

### 6. PR Reviewer Hat (Tier 0 Read-Only Advisory Reviews)

Create `.github/workflows/pr-review.yml` in a target repository to post concise, sticky advisory reviews on PRs (suppressed nitpicks, CODEOWNERS & risk signals, test coverage, and `semver:*` / `changelog:*` label checks):

```yaml
name: Feenky PR Review

on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]
  workflow_dispatch:
    inputs:
      pr_number:
        type: string
        required: true
      dry_run:
        type: string
        required: false
        default: ""

permissions:
  contents: read

jobs:
  pr_review:
    name: Feenky PR Review
    permissions:
      contents: read
      issues: write
      pull-requests: write
    uses: mhoofman/feenky/.github/workflows/pr-review-agent.yml@v1
    with:
      pr_number: ${{ inputs.pr_number || '' }}
      dry_run: ${{ inputs.dry_run || '' }}
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      APP_PRIVATE_KEY: ${{ secrets.APP_PRIVATE_KEY }}
```

### 7. Opt-in CI Autofix Hat (Tier 1, `feenky:autofix`)

Create `.github/workflows/ci-autofix.yml` in a target repository to run bounded, control-plane-protected CI fixes on non-Dependabot PRs that carry an authorized `feenky:autofix` label:

```yaml
name: Feenky CI Autofix

on:
  workflow_run:
    workflows: ["CI"]
    types: [completed]
  workflow_dispatch:
    inputs:
      pr_number:
        type: string
        required: true
      dry_run:
        type: string
        required: false
        default: ""

permissions:
  contents: read

jobs:
  ci_autofix:
    name: Feenky CI Autofix
    permissions:
      contents: read
      actions: read
      checks: read
      issues: read
      pull-requests: read
      id-token: write
    uses: mhoofman/feenky/.github/workflows/ci-autofix-agent.yml@v1
    with:
      pr_number: ${{ inputs.pr_number || '' }}
      dry_run: ${{ inputs.dry_run || '' }}
    secrets:
      GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
      APP_PRIVATE_KEY: ${{ secrets.APP_PRIVATE_KEY }}
```

### 8. Weekly Fleet Patrol (Tier 0 Cross-Repo Digest)

`.github/workflows/fleet-patrol.yml` runs weekly in `mhoofman/feenky` (`cron: "0 13 * * 1"`) using `scripts/fleet_patrol.py` to sweep configured repositories (`FLEET_REPOS`, defaulting to `mhoofman/feenky,mhoofman/playtubes,mhoofman/live_timing`) and report:

- Open `needs-human`, `dependabot:needs-human`, and `security:needs-human` PRs/issues
- Open `feenky:proposal` issues awaiting approval
- Pinned `mhoofman/feenky` workflow/action SHA drift relative to the latest stable `vX.Y.Z` release
- Open Dependabot PRs and Dependabot security alert counts (when enabled)
- Unreleased commits ahead of the latest stable `v*` tag

Because `mhoofman/feenky` is public, private repository titles, item numbers, URLs, workflow filenames, and raw error details are **redacted** from public logs and `$GITHUB_STEP_SUMMARY` (`--redact-private`). Full digests are delivered exclusively via AWS SNS (`AWS_NOTIFY_ROLE_ARN`, `SNS_TOPIC_ARN`, `AWS_REGION`). To read across private repos, install the Feenky GitHub App with read-only `Contents`, `Issues`, `Pull requests`, and `Vulnerability alerts` access on each target repository.

### 9. Standalone `run-agy` Action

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
