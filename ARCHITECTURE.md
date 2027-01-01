# Feenky Architecture & Charter

Feenky (`mhoofman/feenky`) is `@mhoofman`'s autonomous developer and maintainer surrogate across personal and open-source GitHub repositories. Because active development happens in bursts, Feenky bridges the quiet periods—keeping dependencies healthy, surfacing high-signal improvements, and executing approved work on a calm, bounded cadence.

## Charter

- **Repository rules win:** Feenky inherits each target repository's `AGENTS.md`, `CODEOWNERS`, `SECURITY.md`, and `ROADMAP.md` as its operating contract. Repository CI is always the source of truth for builds, tests, lints, and security scans.
- **Fail-closed guardrails:** Every write-capable workflow relies on deterministic, zero-dependency Python 3 stdlib gates rather than prompt instructions alone.
- **Human escalation over guessing:** When risk, ambiguity, or blast radius crosses a threshold, Feenky stops and escalates (`needs-human`, `dependabot:needs-human`, or `security:needs-human`, plus optional AWS SNS notification).

## Hat Model & Autonomy Tiers

Rather than one monolithic prompt, Feenky operates through narrowly-scoped **hats** paired with explicit **autonomy tiers**:

| Tier | Mode | Capabilities | Safeguards |
| --- | --- | --- | --- |
| **Tier 0** | Observe & Advise | Plans, research proposals, PR reviews, fleet digests, comments, labels | `allow-edits: "false"`, clean working tree enforced by `actions/run-agy` |
| **Tier 1** | Propose & Iterate | Branch-scoped PRs and bounded CI fixes on Feenky branches | Control-plane gate, actor gate, WIP caps; **human merges** |
| **Tier 2** | Act & Merge | Auto-merge/act on routine maintenance | Deterministic policy gates + green repo CI required |

| Hat | Tier | Status | Roadmap |
| --- | --- | --- | --- |
| **Janitor / Dependabot** | Tier 2 | Live (`.github/workflows/dependabot-agent.yml@v1`) | Baseline |
| **Scout** | Tier 0 | Implemented (`.github/workflows/scout-agent.yml`, `schemas/scout-proposal.schema.json`) | Stage 2 (#3) |
| **Builder & `@feenky` ChatOps** | Tier 1 / 0 | Implemented (`.github/workflows/implement-agent.yml`, `.github/workflows/chatops-agent.yml`, `schemas/chatops-plan.schema.json`) | Stage 3 (#4) |
| **Reviewer & CI Autofix** | Tier 0 / 1 | Implemented (`.github/workflows/pr-review-agent.yml`, `.github/workflows/ci-autofix-agent.yml`, `schemas/pr-review.schema.json`) | Stage 4 (#5) |
| **Fleet Steward** | Tier 0 | Implemented — manual/summary-only (`.github/workflows/fleet-patrol.yml`, `scripts/fleet_patrol.py`) | Stage 5 (#6) |

## Shared Deterministic Guardrails

All gates live under `scripts/`, use Python 3 standard library only, always exit `0` with structured JSON output (and optional `--github-output`), and have `unittest` coverage under `scripts/tests/`:

- **[`scripts/control_plane_gate.py`](scripts/control_plane_gate.py):** Shared immutable path protection (with standalone CLI evaluation) blocking automated edits to `.github/**`, `.gemini/**`, `.claude/**`, `.cursor/**`, `.codex/**`, and agent instruction files (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `COPILOT.md`).
- **[`scripts/actor_gate.py`](scripts/actor_gate.py):** Verifies triggering actor logins, bot restrictions, `author_association`, and issue `labeled`/`unlabeled` event provenance (fail-closed) to prevent prompt injection on public repos and ChatOps triggers.
- **[`scripts/wip_gate.py`](scripts/wip_gate.py):** Enforces WIP caps on open `feenky:proposal` issues (default `3`) and open non-Dependabot Feenky PRs (default `1`) so quiet periods never accumulate stale PR queues.
- **[`scripts/dependabot_gate.py`](scripts/dependabot_gate.py):** Dependabot-specific supply-chain gate built on `control_plane_gate.py` (squash-merge repository setting check, semver mode enforcement, and dynamic manifest/lockfile diff bounding).
- **[`scripts/check_pr_checks.py`](scripts/check_pr_checks.py):** Aggregates GitHub Check Runs and Commit Statuses, deduplicating reruns and ignoring self-checks.
- **[`scripts/scout_proposals.py`](scripts/scout_proposals.py):** Builds read-only Scout audit prompts (with `ROADMAP.md` non-goals and closed proposal comments for taste alignment), deduplicates proposals, and renders `feenky:proposal` issue bodies.
- **[`scripts/chatops_parser.py`](scripts/chatops_parser.py):** Parses `@feenky plan`, `@feenky implement`, `@feenky fix-ci`, and `@feenky review` commands from GitHub comments while ignoring code fences and blockquotes and enforcing issue vs. PR context.
- **[`scripts/builder_agent.py`](scripts/builder_agent.py):** Deterministic helpers for Builder and ChatOps workflows (authorized PR review/CI follow-up selection with bounded retries, fail-closed `feenky:approved` issue selection, Conventional Commit title formatting, prompt builders, and PR/plan renderers).
- **[`scripts/pr_review.py`](scripts/pr_review.py):** Deterministic helpers for the Tier 0 PR Reviewer hat (PR eligibility, CODEOWNERS matching, risk/label inspection, anti-noise prompt builder, strict schema validator, and sticky advisory comment renderer).
- **[`scripts/ci_autofix.py`](scripts/ci_autofix.py):** Deterministic helpers for the opt-in Tier 1 CI Autofix hat (`feenky:autofix` label presence and fail-closed `actor_gate.py` label-event verification, fork/Dependabot exclusion, bounded retry counting, prompt builder, and comment renderers).
- **[`scripts/fleet_patrol.py`](scripts/fleet_patrol.py):** Cross-repo Tier 0 health collector and summary renderer (open `needs-human` items, `feenky:proposal` queue, pinned `mhoofman/feenky` SHA drift, Dependabot PRs/alerts, unreleased commits since last `v*` tag) with fail-closed redaction of private repository details for on-demand Actions summary output (no SNS).
- **[`actions/run-agy/action.yml`](actions/run-agy/action.yml):** Headless Antigravity CLI composite action enforcing clean working trees on read-only (`allow-edits: "false"`) runs.

## The "Compass" Convention (`ROADMAP.md`)

Target repositories can include a lightweight `ROADMAP.md` sibling to `AGENTS.md` to steer Scout and Builder runs:

```markdown
# Roadmap

## Approved Backlog
- Concrete, ready-to-implement items (prefer linking issues).

## Research Themes
- Areas where Feenky Scout should look for improvements.

## Non-Goals / Taste Guardrails
- Patterns, dependencies, or features this repo intentionally avoids.
```

## Standard Label Taxonomy

| Label | Purpose |
| --- | --- |
| `feenky:proposal` | Read-only improvement proposal opened by Scout (counts against proposal WIP cap) |
| `feenky:approved` | Human-approved issue eligible for Builder (verified via `actor_gate.py`) |
| `feenky:ready` | Feenky PR with passing CI, ready for human review (counts against PR WIP cap) |
| `feenky:autofix` | Opt-in label enabling bounded CI autofix on a PR (counts against PR WIP cap) |
| `needs-human` | General escalation requiring human judgment or intervention |
| `dependabot:needs-human` | Dependabot PR escalated for human review |
| `security:needs-human` | Security-sensitive PR escalated for human review |
