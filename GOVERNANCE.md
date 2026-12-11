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
- Changes from other contributors need the owner's approval; protect CODEOWNERS
  itself. While the owner is the only identity with write access, the `main`
  ruleset requires one approval without code-owner review, so the Dependabot
  workflow can approve a commit that Dependabot alone authored and pushed,
  after CI passes on it.
- Dismiss stale approvals after new changes and resolve review conversations.
- Avoid approving and releasing one's own change without a second reviewer.
- A sole-maintainer project cannot provide independent review of its own
  changes. Here the maintainer merges own PRs through a review-only admin
  bypass and approves others' PRs instead of bypassing; non-admin merges need
  an approval after the last push and nobody bypasses required checks. Remove
  the bypass and restore code-owner review before any other identity receives
  write access.

## Repository

Approved ownership and private reporting routes are defined in
[.github/maintainers.json](.github/maintainers.json), not inferred from prose.
The governance gate validates that structured source, matching CODEOWNERS, and
issue-intake repository links and labels; it does not parse contact or ownership
claims in prose documents. Hosted rulesets and security features are configured
through [GitHub setup](docs/github-setup.md); committed configuration does not
prove hosted enforcement.
