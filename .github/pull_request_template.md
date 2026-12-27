## Summary
<!-- Brief description of the change and linked issue (e.g., Closes #123) -->

## Verification
- [ ] `make ci` passed locally (runs unit tests, workflow/schema validation, and linters)

## Release & Governance
- [ ] PR title uses Conventional Commits (`feat:`, `fix:`, `security:`, `chore:`, `ci:`, `docs:`, or `!:` for breaking changes — drives `release-please`)
- [ ] Sensitive paths in `.github/CODEOWNERS` (`.github/`, `actions/`, `scripts/`, `schemas/`, `.devcontainer/Dockerfile`) flagged for human review
- [ ] Backward compatibility with `@v1` callers verified (or breaking change explicitly called out)
