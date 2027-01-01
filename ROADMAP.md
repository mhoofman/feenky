# Feenky Roadmap

This file is Feenky's own **Compass** (see [ARCHITECTURE.md](ARCHITECTURE.md)) guiding Scout audits and Builder priorities.

## Approved Backlog

Stages 1–5 of [#1](https://github.com/mhoofman/feenky/issues/1) are implemented:

- [#2](https://github.com/mhoofman/feenky/issues/2) — Stage 1: Charter, hat architecture, and shared security gates (completed).
- [#3](https://github.com/mhoofman/feenky/issues/3) — Stage 2: Scout hat (completed).
- [#4](https://github.com/mhoofman/feenky/issues/4) — Stage 3: Builder hat and `@feenky` ChatOps dispatcher (completed).
- [#5](https://github.com/mhoofman/feenky/issues/5) — Stage 4: PR Reviewer and opt-in CI Autofix hats (completed).
- [#6](https://github.com/mhoofman/feenky/issues/6) — Stage 5: Multi-repo rollout and Weekly Fleet Patrol (completed).

Ready for post-Stage-5 Scout proposals and approved follow-up work.

## Research Themes

- Prompt-injection resilience and least-privilege GitHub App token boundaries across public and private repos.
- Reducing GitHub Actions runtime and Gemini API token usage via better short-circuiting and prompt budgeting.
- Reusing deterministic Python 3 stdlib helpers cleanly across multiple hats without code duplication.

## Non-Goals / Taste Guardrails

- **No third-party Python dependencies under `scripts/`:** keep all helpers pure stdlib so caller runners never run `pip install`.
- **No weakening of control-plane protections:** never bypass `scripts/control_plane_gate.py`, `scripts/actor_gate.py`, `scripts/wip_gate.py`, or read-only `actions/run-agy` checks.
- **No noisy PR queues:** respect WIP caps and dry-run defaults; never push unbounded autonomous proposals or PRs.
- **No custom release/changelog scripts:** use `release-please` and Conventional Commits.
