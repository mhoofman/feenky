# Feenky Roadmap

This file is Feenky's own **Compass** (see [ARCHITECTURE.md](ARCHITECTURE.md)) guiding Scout audits and Builder priorities.

## Approved Backlog

- [#3](https://github.com/mhoofman/feenky/issues/3) — Stage 2: Verify the Scout hat (`scout-agent.yml`) via `workflow_dispatch` dry-run and live run on a real repo.
- [#4](https://github.com/mhoofman/feenky/issues/4) — Stage 3: Build the Builder hat (`implement-agent.yml`) and `@feenky` ChatOps dispatcher (`chatops-agent.yml`).
- [#5](https://github.com/mhoofman/feenky/issues/5) — Stage 4: Add PR Reviewer and opt-in CI Autofix hats.
- [#6](https://github.com/mhoofman/feenky/issues/6) — Stage 5: Multi-repo rollout and Weekly Fleet Patrol (`playtubes`, `live_timing`, `feenky`, `puma-metrics`).

## Research Themes

- Prompt-injection resilience and least-privilege GitHub App token boundaries across public and private repos.
- Reducing GitHub Actions runtime and Gemini API token usage via better short-circuiting and prompt budgeting.
- Reusing deterministic Python 3 stdlib helpers cleanly across multiple hats without code duplication.

## Non-Goals / Taste Guardrails

- **No third-party Python dependencies under `scripts/`:** keep all helpers pure stdlib so caller runners never run `pip install`.
- **No weakening of control-plane protections:** never bypass `scripts/control_plane_gate.py`, `scripts/actor_gate.py`, `scripts/wip_gate.py`, or read-only `actions/run-agy` checks.
- **No noisy PR queues:** respect WIP caps and dry-run defaults; never push unbounded autonomous proposals or PRs.
- **No custom release/changelog scripts:** use `release-please` and Conventional Commits.
