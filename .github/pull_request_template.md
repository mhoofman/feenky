## Summary
<!-- Brief description of the change and linked issue (e.g., Closes #123) -->

## Verification
- [ ] `make ci` passed locally (runs unit tests, workflow/schema validation, and linters)

## Release & Governance
- [ ] SemVer/changelog labels considered (`semver:patch` / `semver:minor` / `semver:major`, `changelog:ignore`, `auto-release:patch` — see `AGENTS.md`)
- [ ] Sensitive paths in `.github/CODEOWNERS` (`.github/`, `actions/`, `scripts/`, `schemas/`, `.devcontainer/Dockerfile`) flagged for human review
- [ ] Backward compatibility with `@v1` callers verified (or breaking change explicitly called out)
