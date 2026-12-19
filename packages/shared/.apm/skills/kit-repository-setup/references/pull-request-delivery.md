# Pull-request delivery loop

[`pr_delivery.py`](../assets/pr_delivery.py) is an operator-run, stdlib-only
helper that takes a feature branch through a protected default branch:
commit staged changes with the repository hooks, push, open the pull request, wait for
every check, hand failures to a supervised coding agent, republish, and
squash-merge. It needs Git, the [GitHub CLI](https://cli.github.com/manual/)
signed in with `gh auth login`, and an interactive terminal.

## One command

Taskfile exposes one `pr` target; editor tasks only launch it. Without a step
name the helper runs the whole delivery (`loop`).

| Task | Runs | Remote change |
| --- | --- | --- |
| `task pr -- status` | `status`: read-only preflight | None |
| `task pr -- [options]` | The whole delivery from any stage | Push, pull request, merge |

The helper never stages or restages files. Stage only the changes you want
to deliver using your editor or terminal. Partly staged files keep their
unstaged edits. The old `--all` flag and positional paths are not accepted.
With only unstaged or untracked changes, delivery stops before publishing.
With a clean working tree, it can resume an existing delivery without a commit.

Try it in this order:

1. `task pr -- status` prints the branch and base, local and staged changes,
   unpushed commits, the pull request template, the repair agent it would use
   and the pull request with its checks, or the merged pull request that a
   rerun would finish locally.
2. `task pr -- --message "fix(scope): summary"` commits, pushes, opens
   the pull request with the template body, waits for every check including
   CodeQL, repairs failures and then asks before the squash merge. Without
   `--message` it asks for a Conventional Commit message. Started on the base
   branch with staged work, it first moves the work to a new topic branch
   named after the message (`fix/summary`); commits on the base branch that
   `origin` lacks are refused, never moved. After the merge the helper switches
   to the base branch, fast-forwards it and deletes the topic branch locally
   and on `origin`; `--keep-branch` keeps it. With `--auto` the merge is only
   queued, so nothing is deleted or switched locally. If local changes block
   the switch, the helper stops; stash or commit them and rerun the same
   command: it finds the merged pull request and finishes after confirmation. `--merge`
   skips the preliminary merge question (the final confirmation remains),
   `--admin` or `--auto` pass those merge flags, and `--required` waits for,
   and merges on, required checks only.
3. If it stops (declined prompt, timeout, exhausted attempts), fix the cause
   and run the same command again. It resumes from the current state: base
   branch, uncommitted or unpushed work, open pull request, or merged pull
   request. For a draft PR, mark it ready on
   GitHub and then resume; delivery does not wait for CI on a draft.

Task runs the helper from the Taskfile directory, so a relative
`--body-file` resolves against the repository root, not the
directory you launched from.

For recovery, name a single step: `task pr -- publish|checks|repair|merge`.
Because a leading step word selects that step, stage a path with such a name
as `./merge` or `task pr -- loop merge`.

## Subcommands

| Subcommand | Effect | Remote change |
| --- | --- | --- |
| `status` | Read-only preflight described above | None |
| `checks [--required] [--timeout MINUTES] [--interval SECONDS]` | `gh pr checks --watch --fail-fast` (defaults: 60 minutes, 20 seconds); exit 3 while checks are still pending | None |
| `publish [-m/--message M] [--title T] [--base B] [--draft] [--body-file F]` | Commit only staged changes with hooks, push, open the pull request; a given message or title must be a Conventional Commit | Push, new pull request |
| `repair [--agent auto\|copilot\|claude\|manual]` | Wait for the failed runs, write their logs (`gh run view --log-failed`) to a private temporary report and start the agent on it; `auto` picks the first installed CLI; refuses when no check failed | None |
| `merge [--admin \| --auto] [--delete-branch] [--required]` | `gh pr merge --squash --match-head-commit <checked SHA>`; `--admin` and `--auto` are mutually exclusive; `--required` gates on required checks only; `--delete-branch` then switches to the base, fast-forwards it and deletes the branch only if the merge carried every local commit | Merge, branch deletion |
| `loop` (default) | Accepts every `publish`, `checks`, `repair` and `merge` flag except `--delete-branch`, plus `--attempts N` (default 3), `--merge`, `--keep-branch` and `--fix-message M`. Runs `publish`, `checks`, `repair`, republish until green or the budget is spent, then asks to `merge` and deletes the branch unless kept | All of the above |

Exit status: 0 success, 1 failed checks or a refused action, 2 usage error,
3 checks still pending at the deadline.

## Safety contract

- Every commit and remote mutation asks for confirmation. `publish`, `repair`,
  `merge` and `loop` refuse to start without an interactive terminal.
- `publish` refuses to run from the default branch or the chosen base; the
  loop first moves staged base-branch work to a topic branch. Fork pull
  requests that share the branch name are ignored.
- After a push it waits until the pull request shows the pushed commit, so it
  never reports the previous commit's checks. Green checks count only after a
  short settle period in which no new check (such as CodeQL) registered, and a
  failed `gh pr checks` query is an error, not a pending check.
- A rerun never republishes commits a merged pull request already contains.
- A failed commit preserves hook output. The helper never folds hook
  rewrites or unstaged edits into a retry.
- Commits always run the hooks. The helper never passes `--no-verify`,
  force-pushes, rewrites history, or merges with a merge commit.
- Delivery selects the PR targeting the requested base and pins both the
  PR number and the head commit whose checks were observed, so a push that
  lands after the checks cannot be merged unreviewed. If the head moves while
  checks run, the round reports pending and does not merge.
- A new pull request needs a body: pass `--body-file`, or, when the repository
  has a pull request template, the helper opens a private copy of it in
  `git var GIT_EDITOR` and refuses an empty or unchanged body. Without a
  template, the body lists the branch's commit subjects.
- The repair agent only edits the working tree. Review the fixes and stage
  them yourself in another terminal before continuing, or stop and rerun
  after staging. The loop refuses an empty or unchanged repair selection
  and paths outside the repair or previously rejected commit. Confirm the
  new staged selection separately before the next commit.
- A round in which the agent changed nothing and no failed run could be
  rerun stops the loop instead of spinning.
- Agents never run the helper: the shared tool guard denies interpreter and
  `task pr` invocations of it (`pull-request-delivery`). The read-only
  `task pr -- status` stays available.

## Why this shape

- Protected branches that require pull requests, status checks, code scanning
  and linear history reject direct pushes and merge commits; squash merge keeps
  history linear
  ([rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/available-rules-for-rulesets)).
- `gh pr checks --watch` exits 8 while checks are pending
  ([manual](https://cli.github.com/manual/gh_pr_checks)); the helper maps that
  to exit 3 rather than treating it as failure.
- `gh pr merge --match-head-commit` refuses to merge a different head
  ([manual](https://cli.github.com/manual/gh_pr_merge)).
- `gh run view --log-failed` and `gh run rerun --failed` give the failed log
  and a retry for flaky jobs
  ([view](https://cli.github.com/manual/gh_run_view),
  [rerun](https://cli.github.com/manual/gh_run_rerun)).
- `copilot -i PROMPT` starts an interactive Copilot CLI session that keeps the
  operator in the loop for tool approvals
  ([Copilot CLI](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/use-copilot-cli)).
- The repair prompt (Copilot or Claude) limits edits to the files the failures
  implicate. An approval request from the tool guard in that session means the
  agent wants to change a tooling, workflow, hook, agent, dependency or
  repository metadata file. Approve it only when the failure is in that file;
  otherwise decline it and ask the agent to fix the failure without that edit.

## Limitations

- Copilot code review comments are advisory, not checks; resolve them on the
  pull request.
- A merge queue, if configured, replaces the direct merge; use `--auto`.
- Required approvals still need a reviewer, or `--admin` where the operator is
  allowed to bypass.
- The loop does not certify the agent's edits; the checks and review do.
- An editor task runner can start the helper outside the shell guard; the
  terminal confirmations still apply.
- Consumers get the helper through the pinned profile release; a release that
  predates it has no `pr` task to run.
