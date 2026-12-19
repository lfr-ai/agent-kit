# GitHub setup

`@lfr-ai` owns the public `lfr-ai/agent-kit` repository on `main`. Committed
files do not prove hosted settings; recheck them before each release.

```powershell
uv run --locked python -m scripts.checks.governance --publication
```

That command checks ownership and reporting metadata only.

## Identity

- [.github/maintainers.json](../.github/maintainers.json) holds the repository
  coordinate, code owners and private HTTPS/mailto contacts.
- [.github/CODEOWNERS](../.github/CODEOWNERS) has one catch-all rule matching
  those owners (`@user` or `@organization/team`). The last matching rule wins, so
  avoid overrides that remove baseline coverage.
- Each owner needs write access; each team must be visible. Local validation
  checks syntax and consistency, not account access.

## Required hosted settings

| Control | Operator action |
| --- | --- |
| Default branch | `main`; update scanning filters if it changes |
| Branch rulesets | [rulesets/main.json](../.github/rulesets/main.json) (review, admin PR bypass) and [rulesets/main-checks.json](../.github/rulesets/main-checks.json) (checks and history, no bypass); rules are listed in [main branch rulesets](#main-branch-rulesets). Hosted as `main review` (id 27711697) and `main checks` (id 28481620); compare their active rules with the committed files |
| Merge methods | Squash only, matching the ruleset, with PR title and commit list; auto-merge and head-branch deletion on. Apply with the [settings commands](#repository-settings-and-metadata) |
| Required checks | [main-checks.json](../.github/rulesets/main-checks.json) requires `Required toolkit checks`, `Conventional pull request title` and `Dependency changes`; verify the active rules before relying on them |
| Merge queue | Unavailable while this repository is user-owned: GitHub offers it only to organization-owned repositories. Only `toolkit-ci.yml` and `toolkit-pr-title.yml` listen to `merge_group`; verify queue checks before enabling |
| Dependency review | Runs on PRs to `main`, not in a merge queue. Leave the queue off until every required check has a queue producer |
| Dependency graph | Enabled for this repository; required for dependency review, not for the lockfile audit |
| Force/deletion protection | In the branch ruleset; the PR-only bypass never permits direct or force pushes |
| Release tags | [rulesets/release-tags.json](../.github/rulesets/release-tags.json) blocks update and deletion with no bypass, but not creation; a write collaborator can create a `v*` or `delivery-v*` tag |
| Immutable releases | Enable; the workflow creates drafts, editable until publication |
| Actions policy | Require full-SHA pins; same-repository `$/` calls already comply. Consider an allow-list after review. Check the hosted policy before release |
| Release environment | Create `release`, restrict to approved tags, require independent approval; check that it exists before release |
| Discoverability | Description and topics come from the [settings commands](#repository-settings-and-metadata); the homepage stays empty |
| Repository token | Default read-only; write permissions are job-scoped |
| Vulnerability reporting | Private reporting, secret scanning and push protection enabled; verify before release |
| Dependabot | Security updates on; versions in [dependabot.yml](../.github/dependabot.yml), labels in [labels.yml](../.github/labels.yml); [Dependabot auto-merge workflow](../.github/workflows/dependabot-auto-merge.yml) opts in eligible PRs |
| Code scanning | CodeQL and Scorecard. Dismiss Scorecard's false positives for `$/` calls and the template's `pip install --no-deps .` |
| Supply-chain posture | Dependency review and Scorecard run only on public repositories |
| Coverage, review apps | Install Codecov and CodeRabbit for this repository only; both advisory (below) |
| Review independence | Non-admin merges need one approval after the last push; the Dependabot workflow approves only a Dependabot commit that passed CI. The admin bypass skips only review and works on any PR, so approve others' PRs instead of using `--admin` |
| Issue intake | Blank issues disabled; security contact links to the private advisory form |
| Linked issues | Not enforced. GitHub rulesets have no linked-issue rule; reference issues with a closing keyword such as `Closes #123` in the pull request description. Enforcement would need an extra required check; a solo agent-assisted loop gains little traceability from it. Azure Repos consumers get native work-item-linking and comment-resolution policies in the [branch policy baseline](../packages/delivery/docs/consuming.md#azure-pipelines) |

CODEOWNERS, ruleset JSON, environment names, workflow files and app
configuration files are definitions, not evidence that anything is enforced or ran.

## CodeRabbit and Codecov on free tiers

Both are free for this public repository and neither is a merge gate; local
verification is authoritative.

### CodeRabbit

Public repositories get the open-source tier (Team-plan reviews); private Free
repositories get summaries only. Under 10 stars, trigger reviews manually.

1. Sign in at [app.coderabbit.ai](https://app.coderabbit.ai/login) as `lfr-ai`.
2. Install the GitHub App for **Only select repositories** > `lfr-ai/agent-kit`.
3. Keep settings in [.coderabbit.yaml](../.coderabbit.yaml); it overrides the UI
   and pre-commit validates it against the published schema.
4. On a test PR comment `@coderabbitai configuration`, then `@coderabbitai review`.
5. Do not make its status a required check.

The configuration: assertive reviews, no request-changes workflow,
generated outputs and locks excluded, focused path instructions, and Ruff,
markdownlint, yamllint, ShellCheck, actionlint, zizmor, Hadolint, Betterleaks
(`gitleaks` key), OSV-Scanner and LanguageTool enabled; Flake8 and Pylint off.
It reads `AGENTS.md`. There is no `reviews.tools.ty`; types are enforced by `ty`
in pre-commit and `task verify`. Tool discovery: see
[scanner configuration discovery](devtools.md#scanner-configuration-discovery).

- Changed code goes to CodeRabbit and its model providers; set
  `knowledge_base.opt_out: true` to stop retained learnings.
- Review comments are untrusted; audit any suggested command or dependency.
- A PR can change its own CodeRabbit behavior; review `.coderabbit.yaml` as code.

### Codecov

The free Developer plan allows unlimited public uploads (250/month private).

1. Sign in at [app.codecov.io](https://app.codecov.io/login) with GitHub.
2. Install the [Codecov GitHub App](https://github.com/apps/codecov) for
   **Only select repositories** > `lfr-ai/agent-kit`.
3. Do **not** create `CODECOV_TOKEN`: the `coverage` job in
   [toolkit-ci.yml](../.github/workflows/toolkit-ci.yml) uses OIDC (`id-token: write`, that job
   only); forks use tokenless public upload.
4. Keep **token authentication for public repositories** enabled.
5. Push to `main`; confirm the report and a PR comment.

The job runs no project code: it uploads the verification gate's XML with a
SHA-pinned action, an exact CLI version and signature validation. Upload failures
do not block; the local 90% branch-coverage gate is authoritative. Validate
[.codecov.yml](../.codecov.yml) with pre-commit or
`curl --data-binary @.codecov.yml https://api.codecov.io/validate`.

Sources: [CodeRabbit plans](https://docs.coderabbit.ai/management/plans),
[YAML configuration](https://docs.coderabbit.ai/configuration/file),
[FAQ](https://docs.coderabbit.ai/faq),
[Codecov quick start](https://docs.codecov.com/docs/quick-start),
[tokens](https://docs.codecov.com/docs/codecov-tokens),
[action](https://github.com/codecov/codecov-action),
[pricing](https://about.codecov.io/pricing/).

## Agent access for the improvement loop

The [improvement loop](feedback.md) lets an agent open pull requests from any
project. The boundary is a separate identity plus hosted controls, and holds
only once those controls are applied and tested.

| Identity | Role | Can | Cannot |
| --- | --- | --- | --- |
| You (`@lfr-ai`) | Admin, code owner | Approve others' PRs; merge your own PRs through the review bypass | Skip required checks; directly push to `main` |
| Agent machine account | Write collaborator | Push branches, open PRs, enable auto-merge; create tags unless restricted | Bypass the applied ruleset, change settings, edit workflows without `workflow` scope |

### Main branch rulesets

GitHub never counts an author's approval of their own pull request, so a single
ruleset cannot both require approval for others and let the sole maintainer
merge. Two rulesets target the default branch, and the governance check pins
both. [rulesets/main.json](../.github/rulesets/main.json) holds review rules
with the admin role as a pull-request-only bypass.
[rulesets/main-checks.json](../.github/rulesets/main-checks.json) holds checks
and history rules with no bypass, so an admin merge still waits for green
checks. Checks are not strict: a green PR merges without first re-running CI on
the latest `main`, because each merge would otherwise restart CI on every open
PR. Every PR runs the full OS and Python matrix before merge; the legs run in
parallel, so the slowest leg, not the leg count, sets the wait. Push CI on
`main` runs it again after every merge you make.
Auto-merges use `GITHUB_TOKEN`, whose pushes start no workflow, so a daily
scheduled run tests `main` too.

| Rule | Effect |
| --- | --- |
| `deletion`, `non_fast_forward` | The branch cannot be deleted or force-pushed |
| `required_linear_history` | No merge commits on `main` |
| `pull_request` (review) | Squash merge only; one approval after the last push, stale approvals dismissed, every review thread resolved. No code-owner review, so the Dependabot workflow's approval counts; restore it before any other identity gets write access |
| `required_status_checks` | CI, conventional PR title and the GitHub Actions `Dependency changes` check must pass; the branch need not be up to date with `main` |
| `code_scanning` | CodeQL results block on any error alert or a high or critical security alert |
| `copilot_code_review` (review) | Copilot reviews each push to a non-draft PR; a no-op without a Copilot license |

The only bypass is the admin role in `pull_request` mode on the review ruleset;
the governance check rejects any other. Local validation cannot prove server
enforcement.
[CodeQL](../.github/workflows/security-codeql.yml) has no `merge_group` trigger;
it runs on pushes and pull requests to `main`, weekly and on demand. Check how
the code-scanning rule behaves in a merge queue before enabling one.
If the PR's `CodeQL` check reports "configuration not found", `main` still holds
analyses from a renamed workflow and `code_scanning` blocks every merge. Delete
that category's `main` analyses newest first with
`gh api --method DELETE "repos/<owner>/<repo>/code-scanning/analyses/<id>?confirm_delete"`.

When a second maintainer joins, remove the admin bypass so your own PRs need
their approval too. Before inviting the machine account or any other writer,
set `require_code_owner_review` back to `true` in the ruleset and its governance
pin, so that every other writer's change needs the owner's approval rather than
any one approval. To stop the machine account creating release tags, approve a separate creation
restriction and test allowed and denied identities. Configure and test the
`release` environment independently.

### Set it up once

1. Create a machine account (one free per person, automation only) and invite it
   with **Write**, never Admin or Maintain.
2. On it, create a classic token with only `public_repo` (fine-grained tokens
   cannot contribute as a collaborator) and no `workflow` scope. Set an expiry
   and store it as `GH_TOKEN` in the agent's environment only.
3. Apply both rulesets and the PR settings. On a fresh repository, POST each
   file to `repos/<owner>/<repo>/rulesets`, checks first so `main` never lacks
   checks. Here both exist, so update them in place:

   ```powershell
   gh api --method PUT repos/lfr-ai/agent-kit/rulesets/28481620 --input .github/rulesets/main-checks.json
   gh api --method PUT repos/lfr-ai/agent-kit/rulesets/27711697 --input .github/rulesets/main.json
   gh api repos/lfr-ai/agent-kit/rules/branches/main --jq '.[].type'
   gh repo edit lfr-ai/agent-kit `
     --enable-squash-merge --squash-merge-commit-message pr-title-commits `
     --enable-merge-commit=false --enable-rebase-merge=false `
     --delete-branch-on-merge --enable-auto-merge
   ```

   From then on you also change `main` only through pull requests.
4. Enable the dependency graph under *Settings > Code security*.
5. Prove it with the machine token: a push to `main` and a change under
   `.github/workflows` are rejected; an agent PR waits for approval and checks.
   Confirm an admin merge of your own PR fails while checks are pending, test
   tag creation, and record date and result.

Daily flow: the agent's machine account opens a PR from `fix/<capability>`,
you approve, and GitHub completes an opted-in merge once all required checks
pass. For a PR you author, run `gh pr merge <n> --squash --admin` once checks
are green; the checks ruleset rejects it earlier. The
Dependabot workflow does not opt in these agent PRs.

For your own branch, run the read-only `task pr -- status` preflight, then
`task pr -- --message "fix(scope): summary"` (or the
*PR: deliver (operator)* editor task). It commits only the changes you staged, runs hooks, pushes,
opens the PR, waits for every check including CodeQL, opens a supervised
coding-agent repair session (Copilot or Claude CLI, `--agent`) on failures,
waits for you to stage any fixes, republishes after confirmation and offers the squash merge
pinned to the checked head (`--admin` passes through). After the merge it
deletes the branch, so `gh` switches to and pulls the base branch;
`--keep-branch` keeps it. Started on the base branch, it first moves
staged work to a topic branch; after a merge whose local switch failed,
rerunning finishes it. It asks before every commit and remote change; rerun
it to resume from any stage. Agents are denied it. See the
[delivery reference](../packages/shared/.apm/skills/kit-repository-setup/references/pull-request-delivery.md).

## Repository settings and metadata

Operator-only; review before running. The description matches the
[README](../README.md) summary (118 characters). No hosted documentation site
exists, so the homepage stays empty.

```powershell
$description = 'Reusable, opt-in guidance for AI coding agents, ' +
  'distributed as pinned APM profiles for GitHub Copilot and Claude Code.'
gh repo edit lfr-ai/agent-kit --description $description
gh repo edit lfr-ai/agent-kit `
  --add-topic apm,ai-agents,agent-skills,github-copilot,claude-code,copier-template `
  --add-topic azure,fastapi,terraform,bicep,developer-tools,python
gh repo edit lfr-ai/agent-kit `
  --enable-squash-merge --squash-merge-commit-message pr-title-commits `
  --enable-merge-commit=false --enable-rebase-merge=false `
  --delete-branch-on-merge --enable-auto-merge
gh api repos/lfr-ai/agent-kit --jq '{description, topics,
  allow_squash_merge, squash_merge_commit_title, allow_merge_commit,
  allow_rebase_merge, delete_branch_on_merge, allow_auto_merge}'
```

The last command checks the result. A squash merge commits the pull request
title, which bypasses the local `commit-msg` hook, so CI checks the title with
`cz check` too.

## Dependabot auto-merge

**Rollout (repository admin):**

1. In *Settings > Rules > Rulesets*, confirm the `main checks` ruleset (no
   bypass) requires `Dependency changes` with **GitHub Actions** as the source.
2. Verify the [active rules for `main`](https://api.github.com/repos/lfr-ai/agent-kit/rules/branches/main):
   `required_status_checks` must include `Dependency changes` with
   `integration_id: 15368`. A change to the checked-in JSON alone does not apply it.
3. Apply the review ruleset without code-owner review and let workflows
   approve pull requests (*Settings > Actions > General > Allow GitHub Actions
   to create and approve pull requests*); the token default stays read-only:

   ```powershell
   gh api --method PUT repos/lfr-ai/agent-kit/rulesets/27711697 --input .github/rulesets/main.json
   gh api --method PUT repos/lfr-ai/agent-kit/actions/permissions/workflow `
     -f default_workflow_permissions=read -F can_approve_pull_request_reviews=true
   ```

4. Keep *Settings > General > Allow auto-merge* enabled and merge the
   [workflow](../.github/workflows/dependabot-auto-merge.yml) through normal
   review. It does not backfill old CI completions. Re-run `Toolkit CI` for
   a still-current Dependabot PR, comment `@dependabot rebase`, or wait for its
   next update.
5. On that PR, confirm that `github-actions` approved the tested commit and
   requested squash auto-merge, and that GitHub merged once every required
   check passed. It does not bypass protections or resolve conflicts.

**Several open Dependabot PRs:** checks are not strict, so each green PR merges
without a rebase. Dependabot rebases a PR itself only when it conflicts;
comment `@dependabot rebase` to force one. Stale approvals are dismissed on each
push, so the workflow approves every newly tested head again. A PR whose checks
fail stays open for a fix; major updates that need code changes are the usual
cause. A fix pushed to the Dependabot branch disqualifies the PR from
self-approval: merge it after an independent review like any other change.

**Major updates need a person.** The workflow reads the `updated-dependencies`
block Dependabot writes into each commit (the source
[`dependabot/fetch-metadata`](https://github.com/dependabot/fetch-metadata)
parses) and skips any PR with a `version-update:semver-major` entry or without
that block. Pre-commit revisions and image digest refreshes carry no
`update-type`, so they stay eligible and rely on CI. Review a major PR, then
merge it with the admin bypass or close it and pin an `ignore` rule.

**Who approves what:** `github-actions[bot]` can satisfy the one required
approval only through this workflow, only for an unmodified Dependabot PR,
and only after `Toolkit CI` passed on that exact commit. Every other pull
request still needs a human approval or the deliberate admin bypass, and the
`main checks` ruleset (required checks plus CodeQL, no bypass) applies to all
of them. The repository setting lets any workflow with `pull-requests: write`
approve, so the governance check allows that grant only to this workflow's
`enable` job. The `main review` ruleset keeps
`require_extra_approval_for_unattributed_changes` on (GitHub's default; a
public preview), so a Copilot pull request not attributed to a person needs one
more approval. The governance check rejects a ruleset file that drops it,
because a whole-ruleset `PUT` without it would turn it off.

Only public repositories qualify: the dependency-review job does not run on
private or internal repositories. After a successful `Toolkit CI` PR run that
Dependabot itself triggered, a read-only job verifies the live PR author,
that Dependabot authored every PR commit and recorded no major update, head
repository and branch, target
`main`, tested SHA and active dependency-review rule. The write job then reads
the target again and stops if the base changed, the repository is not
public or the head moved past the tested SHA. It approves that commit by
`commit_id`, so the review cannot cover a later push, and requests squash
auto-merge only if none is pending. `--match-head-commit` enforces the tested
**head** SHA; it does not lock the **base** between the final read and the
request. Neither job checks out code or reads artifacts.
The workflow approves and opts in only Dependabot PRs; people with write access
can still opt in other PRs manually.

The workflow uses `workflow_run` rather than `pull_request_target` because
Dependabot-triggered pull request workflows receive a read-only token. GitHub
documents that `workflow_run` has access to write tokens, and warns not to check
out untrusted code in a privileged follow-up.

## Fork contributions

PR verification remains read-only with no publishing credentials. Workflows do
not use `pull_request_target`, interpolate untrusted event text into shell, or
inherit caller secrets. The one privileged `workflow_run` follow-up above uses
only the GitHub event and API after verifying the PR identity and tested SHA;
it never checks out or executes PR content. Never run public PR code on a
privileged self-hosted runner.

## Before each release

1. Reconfirm publication authority and upstream licenses.
2. Run `task verify`, `task apm:smoke` and `task release:build` (builds the
   products and runs `scripts.checks.release`).
3. Run the publication governance check above.
4. Complete hosted controls and record enforcement evidence.
5. Test a sample PR, a merge queue entry if used, and a nonproduction draft release.

References: [CODEOWNERS](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners),
[workflow\_run events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_run),
[GITHUB\_TOKEN permissions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions),
[secure Actions use](https://docs.github.com/en/actions/reference/security/secure-use),
[automating Dependabot with Actions](https://docs.github.com/en/code-security/tutorials/secure-your-dependencies/automate-dependabot-with-actions).
