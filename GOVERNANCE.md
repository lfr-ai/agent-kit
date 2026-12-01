# Governance

## Roles and authority

- Maintainers review changes, triage reports, approve policy changes, and publish releases.
- Contributors submit focused proposals and tests through pull requests.
- Hosting administrators configure permissions, required checks, and release approval.
- Ownership is explicit in [.github/maintainers.json](.github/maintainers.json).

## Decisions

Use a pull request for implementation or a design issue for cross-cutting changes.
Document compatibility and rollback for policy, profile, permission, or runtime changes.
Portable capability content keeps one authoring owner; generated delivery is reviewed.
Maintainers decide unresolved technical questions and record durable decisions.

## Reviews

- Require passing verification and an independent review before merging.
- Require code-owner review for owned changes; protect CODEOWNERS itself.
- Dismiss stale approvals after new changes and resolve review conversations.
- Avoid approving and releasing one's own change without a second reviewer.
- A sole-maintainer project cannot provide independent review of its own
  changes. Here the maintainer merges own PRs through a review-only admin
  bypass and approves others' PRs instead of bypassing; non-admin merges need
  code-owner approval and nobody bypasses required checks. Remove the bypass
  once a second maintainer exists.

## Repository

Approved ownership and private reporting routes are defined in
[.github/maintainers.json](.github/maintainers.json), not inferred from prose.
The governance gate validates that structured source, matching CODEOWNERS, and
issue-intake repository links and labels; it does not parse contact or ownership
claims in prose documents. Hosted rulesets and security features are configured
through [GitHub setup](docs/github-setup.md); committed configuration does not
prove hosted enforcement.
