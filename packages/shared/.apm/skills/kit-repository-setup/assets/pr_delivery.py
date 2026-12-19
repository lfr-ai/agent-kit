# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Operator-run pull-request delivery: commit, push, open, watch, repair, squash-merge.

Without a subcommand the helper runs ``loop``, the one command for a whole
delivery: it starts from wherever the work is (staged on the base branch,
staged or unpushed on a topic branch, open pull request, failing or green
checks, merged but not yet cleaned up locally) and rerunning resumes where the
previous run stopped. The other subcommands are its steps, for recovery.

Subcommands:

- ``status``: read-only preflight: branch, base, local changes, unpushed
  commits, pull request template, repair agent, open pull request and checks.
- ``publish``: commit only the operator's staged changes with hooks (asking for a
  Conventional Commit message when ``--message`` is absent), push the branch
  and open a pull request when none is open. The body comes from
  ``--body-file`` or from the repository template, which opens in the Git
  editor and must be filled in before the pull request is created.
- ``checks``: wait for every check on the pull request, CodeQL included, or only
  the required ones with ``--required``.
- ``repair``: wait for the failed runs to finish, write their logs to a private
  report directory under the temporary directory and open a supervised
  coding-agent session (the first installed of ``copilot -i`` and ``claude`` by
  default) that edits the working tree.
- ``merge``: squash-merge the pull request pinned to its checked head commit.
- ``loop`` (default): publish, watch, repair and republish until the checks pass
  or the attempt budget is spent, then offer the squash merge (``--merge`` skips
  the question; ``--admin`` and ``--auto`` apply either way). The confirmed
  merge deletes the branch locally and on ``origin`` and switches to the
  fast-forwarded base branch, unless ``--keep-branch`` or ``--auto`` is given.
  If that local finish fails, rerunning finds the merged pull request and,
  after confirmation, switches, fast-forwards and deletes the branch. Started
  on the base branch with staged work, it first moves the work to a new
  topic branch named after the commit message; commits on the base branch
  that ``origin`` lacks are refused, never moved or discarded. The merge is
  pinned to the commit whose checks were watched.

Mutating subcommands refuse to start without an interactive terminal, and every
commit and remote mutation asks for confirmation. Publishing never starts from
the default or base branch, and pull requests from forks that reuse the branch
name are ignored. Agents run only the read-only ``status`` step: the shared tool
guard denies the rest, and the repair session only edits files. Commits always run the repository
hooks; the helper never passes ``--no-verify``, force-pushes or rewrites history.
The helper never stages files. Review and stage changes yourself, including
hook rewrites and repairs. A clean tree can resume delivery without a commit.

Exit status: 0 success, 1 failed checks or a refused action, 2 usage error, 3
checks still pending at the deadline.

Example:
    python pr_delivery.py --message "fix(api): handle empty input" --merge
"""

import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from enum import IntEnum, unique
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Final


@unique
class Exit(IntEnum):
    """Process exit codes."""

    OK = 0
    FAILED = 1
    USAGE = 2
    PENDING = 3


_GH_CHECKS_FAILED = 1
_GH_CHECKS_PENDING = 8
_GIT_DIFF_HAS_CHANGES = 1
_CACHED_DIFF = ("git", "diff", "--cached")
_CONVENTIONAL = re.compile(
    r"(?P<type>build|chore|ci|docs|feat|fix|perf|refactor|revert|style|test)"
    r"(?:\([\w./-]+\))?!?: (?P<summary>\S.*)"
)
_SLUG_SEPARATORS = re.compile(r"[^a-z0-9]+")
_SLUG_LENGTH = 40
_NO_CHECKS = "no checks reported"
_LATE_CHECK_SECONDS = 30
_RUN_ID = re.compile(r"/actions/runs/(\d+)")
_FAILED_BUCKETS = frozenset({"fail", "cancel"})
_PR_TEMPLATES = (
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "docs/pull_request_template.md",
    "pull_request_template.md",
)
_RENAME_CODES = frozenset("RC")
_STATUS_PREFIX = 3
_COMMAND_WORDS = 3
_SHORT_SHA = 12
_LOG_TAIL_LINES = 150
_REPORT_PREFIX = "pr-delivery-"
_FIX_MESSAGE = "fix: address failing pull request checks"
_MANUAL = "manual"
_AUTO = "auto"
# Options that take several values come after the prompt so they cannot swallow it.
AGENTS: Final[dict[str, tuple[str, ...]]] = {
    "copilot": ("copilot", "-i", "{prompt}", "--add-dir", "{reports}"),
    "claude": ("claude", "{prompt}", "--add-dir", "{reports}"),
}
_DEFAULT_ATTEMPTS = 3
_DEFAULT_TIMEOUT_MINUTES = 60
_DEFAULT_INTERVAL_SECONDS = 20
_REGISTRATION_SECONDS = 180
_RERUN_SETTLE_SECONDS = 15
_CAPTURE_TIMEOUT_SECONDS = 1800
_SECONDS_PER_MINUTE = 60
_YES = frozenset({"y", "yes"})
_MUTATING_COMMANDS = frozenset({"publish", "repair", "merge", "loop"})


class DeliveryError(Exception):
    """A refused or failed delivery step with an operator-facing message."""


class CommitError(DeliveryError):
    """The commit failed, usually because a repository hook rejected it."""

    def __init__(self, output: str, *, staged: frozenset[str], message: str) -> None:
        """Keep the hook ``output``, confirmed ``staged`` paths and commit ``message``."""
        super().__init__(
            "commit failed; review the output and stage fixes before retrying"
        )
        self.output = output
        self.staged = staged
        self.message = message


type Capture = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]
type Stream = Callable[[Sequence[str], float | None], int]


@dataclass(frozen=True, kw_only=True, slots=True)
class Host:
    """Injected process, terminal and clock access.

    Attributes:
        capture: Runs a command and returns its captured text output.
        stream: Runs a command attached to the terminal with an optional timeout
            in seconds and returns its exit code; raises ``TimeoutExpired``.
        ask: Returns whether the operator confirmed a yes/no question.
        prompt: Returns one line the operator typed in answer to a question.
        say: Writes one progress line for the operator.
        sleep: Waits for a number of seconds.
        clock: Returns monotonic seconds.
        which: Resolves an executable name to a path, or ``None``.
        reports: Parent directory for private per-report directories outside the
            working tree.
    """

    capture: Capture
    stream: Stream
    ask: Callable[[str], bool]
    prompt: Callable[[str], str]
    say: Callable[[str], None]
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    which: Callable[[str], str | None] = shutil.which
    reports: Path = field(default_factory=lambda: Path(tempfile.gettempdir()))


@dataclass(frozen=True, kw_only=True, slots=True)
class PullRequest:
    """Open pull request for the current branch.

    Attributes:
        number: Pull request number.
        url: Browser URL.
        head: Head commit SHA.
        title: Title, which becomes the squash commit subject.
        draft: Whether the pull request is a draft.
        base: Target branch.
    """

    number: int
    url: str
    head: str
    title: str
    draft: bool
    base: str


@dataclass(frozen=True, kw_only=True, slots=True)
class Published:
    """Outcome of one publish step.

    Attributes:
        pull_request: The open pull request.
        committed: Whether a new commit was created.
        pushed: Whether commits were pushed.
    """

    pull_request: PullRequest
    committed: bool
    pushed: bool


@dataclass(frozen=True, kw_only=True, slots=True)
class PublishOptions:
    """What to commit and how to open the pull request.

    Attributes:
        message: Conventional Commit message for staged changes, if any.
        title: Pull request title; defaults to the last commit subject.
        base: Target branch; ``None`` means the repository default branch.
        draft: Whether a new pull request opens as a draft.
        body_file: Operator-written pull request body; ``None`` edits the template.
        allowed: Root-relative paths a repair commit may contain. ``None`` allows
            the operator's initial selection.
    """

    message: str | None = None
    title: str | None = None
    base: str | None = None
    draft: bool = False
    body_file: Path | None = None
    allowed: frozenset[str] | None = None


@dataclass(frozen=True, kw_only=True, slots=True)
class CheckOptions:
    """How long and how often to wait for checks.

    Attributes:
        timeout: Deadline in seconds.
        interval: Poll interval in seconds.
        required: Whether to wait for required checks only.
    """

    timeout: float = _DEFAULT_TIMEOUT_MINUTES * _SECONDS_PER_MINUTE
    interval: int = _DEFAULT_INTERVAL_SECONDS
    required: bool = False


@dataclass(frozen=True, kw_only=True, slots=True)
class MergeOptions:
    """How to squash-merge.

    Attributes:
        admin: Whether to use the administrator review bypass.
        auto: Whether to enable auto-merge instead of merging now.
        delete_branch: Whether to delete the branch after merging.
        required: Whether only required checks must be green before merging.
    """

    admin: bool = False
    auto: bool = False
    delete_branch: bool = False
    required: bool = False


@dataclass(frozen=True, kw_only=True, slots=True)
class LoopOptions:
    """Bounds and choices for the full delivery loop.

    Attributes:
        publish: First publish step.
        checks: Check waiting options.
        merge: Merge options applied once the checks pass.
        ask_merge: Whether to ask before merging green checks.
        agent: Repair agent name from ``AGENTS``, ``auto`` or ``manual``.
        attempts: Maximum publish-and-check rounds.
        fix_message: Commit message for repair commits.
    """

    publish: PublishOptions
    checks: CheckOptions
    merge: MergeOptions
    agent: str
    ask_merge: bool = True
    attempts: int = _DEFAULT_ATTEMPTS
    fix_message: str = _FIX_MESSAGE


def _output(host: Host, argv: Sequence[str], *, strip: bool = True) -> str:
    """Return the standard output of ``argv``; raise ``DeliveryError`` on failure.

    Porcelain output keeps its leading status column, so callers parsing it pass
    ``strip=False``.
    """
    result = host.capture(argv)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip()
        message = f"{' '.join(argv[:_COMMAND_WORDS])} failed: {detail}"
        raise DeliveryError(message)
    return result.stdout.strip() if strip else result.stdout


def _confirm(host: Host, question: str) -> None:
    """Raise ``DeliveryError`` unless the operator confirms ``question``."""
    if not host.ask(question):
        message = f"cancelled: {question}"
        raise DeliveryError(message)


def _names(host: Host, argv: Sequence[str]) -> list[str]:
    """Return the NUL-separated paths ``argv`` prints with ``-z``, unquoted."""
    return [
        name for name in _output(host, [*argv, "-z"], strip=False).split("\0") if name
    ]


def _require_conventional(text: str) -> None:
    """Raise ``DeliveryError`` unless ``text`` is a Conventional Commit subject."""
    subject = text.splitlines()[0] if text else ""
    if not _CONVENTIONAL.fullmatch(subject):
        message = f"not a Conventional Commit subject: {subject!r}"
        raise DeliveryError(message)


def _branch(host: Host) -> str:
    """Return the current branch; raise ``DeliveryError`` on a detached head."""
    branch = _output(host, ["git", "branch", "--show-current"])
    if not branch:
        message = "HEAD is detached; switch to a topic branch first"
        raise DeliveryError(message)
    return branch


def _base(host: Host, base: str | None) -> str:
    """Return ``base`` or the repository default branch."""
    if base:
        return base
    query = [
        "gh",
        "repo",
        "view",
        "--json",
        "defaultBranchRef",
        "--jq",
        ".defaultBranchRef.name",
    ]
    return _output(host, query)


def _root(host: Host) -> Path:
    """Return the working-tree root."""
    return Path(_output(host, ["git", "rev-parse", "--show-toplevel"]))


def _rows(
    host: Host, branch: str, state: str, base: str | None
) -> list[dict[str, object]]:
    """Return same-repository pull requests from ``branch`` in ``state`` into ``base``.

    Fork pull requests can share a branch name, so cross-repository heads are skipped.

    Raises:
        DeliveryError: ``gh pr list`` printed output that is not JSON.
    """
    fields = "number,url,headRefOid,title,isDraft,isCrossRepository,baseRefName"
    argv = ["gh", "pr", "list", "--head", branch, "--state", state, "--json", fields]
    try:
        rows: list[dict[str, object]] = json.loads(_output(host, argv) or "[]")
    except json.JSONDecodeError as error:
        message = f"gh pr list returned unreadable output: {error}"
        raise DeliveryError(message) from error
    return [
        row
        for row in rows
        if not row.get("isCrossRepository")
        and (base is None or row["baseRefName"] == base)
    ]


def _pull_request(row: dict[str, object]) -> PullRequest:
    """Return the ``PullRequest`` described by one ``gh pr list`` row."""
    number = row["number"]
    if not isinstance(number, int):
        message = "gh pr list returned a pull request without a number"
        raise DeliveryError(message)
    return PullRequest(
        number=number,
        url=str(row["url"]),
        head=str(row["headRefOid"]),
        title=str(row["title"]),
        draft=bool(row["isDraft"]),
        base=str(row["baseRefName"]),
    )


def merged_pull_request(
    host: Host, branch: str, base: str, *, fetch: bool = True
) -> PullRequest | None:
    """Return the merged pull request whose head is the local ``HEAD``, if any.

    This is how a rerun after the merge recognizes that only the local finish
    remains. ``fetch=False`` keeps the read-only status path offline; a merged
    head that exists only on GitHub then goes unrecognized.

    Raises:
        DeliveryError: A merged pull request already contains part of ``HEAD``
            and no open pull request carries the newer commits, so republishing
            would reopen merged commits.
    """
    head = _output(host, ["git", "rev-parse", "HEAD"])
    for row in _rows(host, branch, "merged", base):
        merged_head = str(row["headRefOid"])
        if fetch and merged_head != head:
            _fetch_commit(host, merged_head)
        if merged_head == head or _merged_from(host, merged_head, base):
            return _pull_request(row)
        if _reopens(host, merged_head, base) and (
            find_pull_request(host, branch, base=base) is None
        ):
            message = (
                f"#{row['number']} already merged {branch} at "
                f"{merged_head[:_SHORT_SHA]}; move the newer commits to a "
                f"branch from origin/{base} (git rebase --onto origin/{base} "
                f"{merged_head[:_SHORT_SHA]}) and rerun"
            )
            raise DeliveryError(message)
    return None


def _fetch_commit(host: Host, sha: str) -> None:
    """Fetch ``sha`` from origin when it is not local, so ancestry checks see it.

    A head pushed from elsewhere or created by "Update branch" exists only on
    GitHub; ``git merge-base`` would fail on it rather than answer. A failed
    fetch raises through ``_output`` rather than making a merged branch look
    unmerged.
    """
    known = host.capture(["git", "cat-file", "-e", f"{sha}^{{commit}}"])
    if known.returncode != 0:
        _output(host, ["git", "fetch", "--quiet", "origin", sha])


def _merged_from(host: Host, merged_head: str, base: str) -> bool:
    """Return whether ``HEAD`` is a branch commit that ``merged_head`` later carried.

    A web-UI merge after "Update branch" or a remote push leaves the local
    ``HEAD`` behind the merged head; a ``HEAD`` already on ``origin/<base>``
    is a fresh branch, not that delivery.
    """
    behind = ["git", "merge-base", "--is-ancestor", "HEAD", merged_head]
    on_base = ["git", "merge-base", "--is-ancestor", "HEAD", f"origin/{base}"]
    return (
        host.capture(behind).returncode == 0 and host.capture(on_base).returncode != 0
    )


def _reopens(host: Host, merged_head: str, base: str) -> bool:
    """Return whether ``HEAD`` builds on ``merged_head`` that the base never received.

    A head already on ``origin/<base>`` came in through a merge commit, so a
    reused branch name cut from the base does not republish it.
    """
    on_base = ["git", "merge-base", "--is-ancestor", merged_head, f"origin/{base}"]
    if host.capture(on_base).returncode == 0:
        return False
    ancestor = ["git", "merge-base", "--is-ancestor", merged_head, "HEAD"]
    return host.capture(ancestor).returncode == 0


def find_pull_request(
    host: Host, branch: str, *, base: str | None = None, number: int | None = None
) -> PullRequest | None:
    """Return the unique open same-repository pull request for the given selection."""
    matches = [
        row
        for row in _rows(host, branch, "open", base)
        if number is None or row["number"] == number
    ]
    if not matches:
        return None
    if len(matches) > 1:
        numbers = ", ".join(f"#{row['number']}" for row in matches)
        message = (
            f"open pull requests {numbers} all come from {branch}; close the "
            "extra ones or run delivery with --base <branch>"
        )
        raise DeliveryError(message)
    (row,) = matches
    return _pull_request(row)


def _current_pull_request(host: Host, *, number: int | None = None) -> PullRequest:
    """Return the open pull request of the current branch; raise ``DeliveryError`` if none."""
    branch = _branch(host)
    pull_request = find_pull_request(host, branch, number=number)
    if pull_request is None:
        message = f"no open pull request for {branch}; run publish first"
        raise DeliveryError(message)
    return pull_request


def _message(host: Host, message: str | None) -> str:
    """Return ``message`` or ask the operator for a Conventional Commit subject."""
    text = message or host.prompt("Conventional Commit message: ").strip()
    if not text:
        message = "staged changes need a commit message"
        raise DeliveryError(message)
    _require_conventional(text)
    return text


def _has_staged(host: Host) -> bool:
    """Return whether the index differs from ``HEAD``; raise ``DeliveryError`` on failure."""
    code = host.capture(["git", "diff", "--cached", "--quiet"]).returncode
    if code not in {0, _GIT_DIFF_HAS_CHANGES}:
        message = "git diff --cached failed"
        raise DeliveryError(message)
    return code == _GIT_DIFF_HAS_CHANGES


def _ready_to_commit(host: Host) -> bool:
    """Allow a clean resume but never publish over entirely unstaged work."""
    if _has_staged(host):
        return True
    if _status_paths(host):
        message = (
            "nothing staged; review and stage the intended changes yourself, then rerun"
        )
        raise DeliveryError(message)
    return False


def _index_snapshot(host: Host) -> str:
    """Identify staged changes by path, mode and full object ID, not file contents."""
    return _output(host, [*_CACHED_DIFF, "--raw", "--no-abbrev", "-z"], strip=False)


def _confirm_commit(
    host: Host, staged: Sequence[str], *, message: str, snapshot: str
) -> None:
    """Confirm a specific staged selection, rejecting edits made during the prompt."""
    listed = "\n".join(f"  {path}" for path in staged)
    _confirm(
        host, f"{listed}\nCommit these staged files as '{message.splitlines()[0]}'?"
    )
    if _index_snapshot(host) != snapshot:
        detail = "the index changed during confirmation; review and rerun"
        raise DeliveryError(detail)


def _commit(host: Host, message: str, *, staged: frozenset[str]) -> None:
    """Commit the index once with hooks; raise ``CommitError`` with their output."""
    result = host.capture(["git", "commit", "--message", message])
    text = f"{result.stdout}{result.stderr}".strip()
    host.say(text)
    if result.returncode != 0:
        raise CommitError(text, staged=staged, message=message)


def _push(host: Host, branch: str) -> bool:
    """Push ``branch`` with upstream tracking when it is ahead; return whether it pushed."""
    upstream = host.capture(["git", "rev-parse", "--abbrev-ref", "@{upstream}"])
    if upstream.returncode == 0 and upstream.stdout.strip() == f"origin/{branch}":
        ahead = _output(host, ["git", "rev-list", "--count", "@{upstream}..HEAD"])
        if ahead == "0":
            host.say(f"{branch} is already pushed")
            return False
    _confirm(host, f"Push {branch} to origin?")
    if host.stream(["git", "push", "--set-upstream", "origin", "HEAD"], None) != 0:
        message = "git push failed; pull or rebase the branch yourself, then rerun"
        raise DeliveryError(message)
    return True


def _template(root: Path) -> Path | None:
    """Return the repository pull request template, or ``None``."""
    return next(
        (root / name for name in _PR_TEMPLATES if (root / name).is_file()), None
    )


def _editor(host: Host) -> list[str]:
    """Return the Git editor command split into arguments."""
    text = _output(host, ["git", "var", "GIT_EDITOR"])
    # Windows paths keep their backslashes; quotes are stripped after splitting.
    parts = shlex.split(text, posix=os.name != "nt")
    return [part.strip("\"'") for part in parts]


def _fill_template(host: Host, template: Path) -> Path:
    """Open a private copy of ``template`` in the Git editor and return it once filled.

    Raises:
        DeliveryError: The editor failed or the body was left empty or unchanged.
    """
    original = template.read_text(encoding="utf-8")
    host.reports.mkdir(parents=True, exist_ok=True)
    body = Path(tempfile.mkdtemp(prefix=_REPORT_PREFIX, dir=host.reports)) / "body.md"
    body.write_text(original, encoding="utf-8")
    host.say(f"Fill in the pull request template in your editor: {body}")
    if host.stream([*_editor(host), str(body)], None) != 0:
        message = "the editor exited with an error; the pull request was not opened"
        raise DeliveryError(message)
    text = body.read_text(encoding="utf-8")
    if not text.strip() or text.strip() == original.strip():
        message = (
            f"the pull request body is the unfilled template; edit {body} "
            "and rerun with --body-file, or fill it in when the editor opens"
        )
        raise DeliveryError(message)
    return body


def _body_arguments(host: Host, base: str, body_file: Path | None) -> list[str]:
    """Return ``gh pr create`` body arguments: the operator's body or the commit list."""
    if body_file is not None:
        if not body_file.is_file():
            message = f"--body-file {body_file} does not exist"
            raise DeliveryError(message)
        return ["--body-file", str(body_file)]
    template = _template(_root(host))
    if template is not None:
        return ["--body-file", str(_fill_template(host, template))]
    log = host.capture(["git", "log", "--format=- %s", f"origin/{base}..HEAD"])
    return ["--body", log.stdout.strip() if log.returncode == 0 else ""]


def _open_pull_request(
    host: Host, *, branch: str, base: str, options: PublishOptions
) -> PullRequest:
    """Return the branch's open pull request, creating it after confirmation."""
    existing = find_pull_request(host, branch, base=base)
    if existing is not None:
        host.say(f"Pull request #{existing.number}: {existing.url}")
        return existing
    title = options.title or _output(host, ["git", "log", "-1", "--format=%s"])
    _require_conventional(title)
    _confirm(host, f"Open a pull request '{title}' from {branch} into {base}?")
    argv = ["gh", "pr", "create", "--base", base, "--head", branch, "--title", title]
    argv += _body_arguments(host, base, options.body_file)
    if options.draft:
        argv.append("--draft")
    if host.stream(argv, None) != 0:
        message = "gh pr create failed"
        raise DeliveryError(message)
    created = find_pull_request(host, branch, base=base)
    if created is None:
        message = f"the pull request for {branch} was not found after creation"
        raise DeliveryError(message)
    return created


def publish(host: Host, options: PublishOptions) -> Published:
    """Commit staged work, push the branch and ensure a pull request is open.

    Args:
        host: Process and terminal access.
        options: How to commit the operator's selection and open the pull request.

    Returns:
        The open pull request and whether a commit and a push happened.

    Raises:
        DeliveryError: On the default or base branch, without a message for staged
            work, with a non-conventional message, or when the operator declines.
    """
    branch = _branch(host)
    default = _base(host, None)
    base = options.base or default
    if branch in {base, default}:
        message = f"refusing to publish from {branch}; create a topic branch first"
        raise DeliveryError(message)
    committed = _ready_to_commit(host)
    if committed:
        text = _message(host, options.message)
        snapshot = _index_snapshot(host)
        staged = _names(host, ["git", "diff", "--cached", "--name-only"])
        if options.allowed is not None:
            unexpected = sorted(set(staged) - options.allowed)
            if unexpected:
                listed = "\n".join(f"  {path}" for path in unexpected)
                message = (
                    f"the index holds files this step did not select:\n{listed}\n"
                    "unstage them (git restore --staged <path>) and rerun"
                )
                raise DeliveryError(message)
        _confirm_commit(host, staged, message=text, snapshot=snapshot)
        _commit(host, text, staged=frozenset(staged))
    elif options.allowed:
        message = "the staged repair is missing; review and stage fixes before retrying"
        raise DeliveryError(message)
    pushed = _push(host, branch)
    pull_request = _open_pull_request(host, branch=branch, base=base, options=options)
    return Published(pull_request=pull_request, committed=committed, pushed=pushed)


def _reported_checks(host: Host, number: int, fields: str) -> list[dict[str, str]]:
    """Return the checks ``gh`` reports for pull request ``number``; empty when none yet.

    Raises:
        DeliveryError: ``gh`` failed for another reason, such as authentication,
            so the failure is not mistaken for checks that have yet to start.
    """
    result = host.capture(["gh", "pr", "checks", str(number), "--json", fields])
    if result.returncode != 0 and _NO_CHECKS in f"{result.stderr}{result.stdout}":
        return []
    if not result.stdout.strip():
        if result.returncode == 0:
            return []
        detail = result.stderr.strip() or f"exit status {result.returncode}"
        message = f"gh pr checks failed: {detail}; check gh auth status"
        raise DeliveryError(message)
    try:
        rows = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        message = f"gh pr checks returned unreadable output: {error}"
        raise DeliveryError(message) from error
    return [{key: str(value) for key, value in row.items()} for row in rows]


def _check_names(host: Host, number: int) -> set[str]:
    """Return the names of the checks registered on pull request ``number``."""
    return {row["name"] for row in _reported_checks(host, number, "name")}


def _pr_head(host: Host, number: int) -> str:
    """Return the head commit GitHub currently reports for pull request ``number``."""
    query = ["gh", "pr", "view", str(number), "--json", "headRefOid"]
    return _output(host, [*query, "--jq", ".headRefOid"])


def _await_head(host: Host, number: int, options: CheckOptions) -> str | None:
    """Return the local ``HEAD`` once pull request ``number`` shows it, else ``None``.

    Watching before GitHub moves the head would report the previous commit's checks.
    """
    local = _output(host, ["git", "rev-parse", "HEAD"])
    deadline = host.clock() + min(options.timeout, _REGISTRATION_SECONDS)
    while _pr_head(host, number) != local:
        if host.clock() >= deadline:
            host.say(
                f"#{number} does not show the local HEAD {local[:_SHORT_SHA]}; "
                "push or pull the branch, then rerun"
            )
            return None
        host.sleep(options.interval)
    return local


def wait_for_checks(host: Host, number: int, options: CheckOptions) -> Exit:
    """Wait until the checks of pull request ``number`` finish.

    Args:
        host: Process and terminal access.
        number: Pull request number.
        options: Deadline, interval and required-only selection.

    Returns:
        ``OK`` when all selected checks pass, ``FAILED`` when one fails and
        ``PENDING`` when none were reported or the deadline passed. Workflows
        such as CodeQL can register after the first checks finish, so green
        checks are only reported once no new check appeared during a short
        settle period.
    """
    deadline = host.clock() + options.timeout
    seen = _registered_checks(host, number, options, deadline)
    if not seen:
        return Exit.PENDING
    while (outcome := _watch_once(host, number, options, deadline)) is Exit.OK:
        host.sleep(_LATE_CHECK_SECONDS)
        late = _check_names(host, number) - seen
        if not late:
            return Exit.OK
        if host.clock() >= deadline:
            host.say(f"Checks for #{number} are still registering at the deadline")
            return Exit.PENDING
        host.say(f"More checks registered for #{number}: {', '.join(sorted(late))}")
        seen |= late
    return outcome


def _registered_checks(
    host: Host, number: int, options: CheckOptions, deadline: float
) -> set[str]:
    """Return the first registered check names, or an empty set after the wait."""
    registration = min(deadline, host.clock() + _REGISTRATION_SECONDS)
    while not (names := _check_names(host, number)):
        if host.clock() >= registration:
            host.say(
                f"No checks were reported for #{number}; check the workflow triggers"
            )
            return set()
        host.sleep(options.interval)
    return names


def _watch_once(
    host: Host, number: int, options: CheckOptions, deadline: float
) -> Exit:
    """Watch the registered checks once and map the ``gh`` exit code to an outcome.

    Raises:
        DeliveryError: ``gh`` exited with a code that is not a check outcome.
    """
    argv = ["gh", "pr", "checks", str(number), "--watch", "--fail-fast"]
    argv += ["--interval", str(options.interval)]
    if options.required:
        argv.append("--required")
    try:
        code = host.stream(argv, max(deadline - host.clock(), 0.0))
    except subprocess.TimeoutExpired:
        host.say(f"Checks for #{number} are still running at the deadline")
        return Exit.PENDING
    outcomes = {
        0: Exit.OK,
        _GH_CHECKS_FAILED: Exit.FAILED,
        _GH_CHECKS_PENDING: Exit.PENDING,
    }
    if code not in outcomes:
        message = f"gh pr checks exited with {code}; check gh auth status"
        raise DeliveryError(message)
    return outcomes[code]


def failing_checks(host: Host, number: int) -> list[dict[str, str]]:
    """Return the failed or cancelled checks of pull request ``number``."""
    rows = _reported_checks(host, number, "name,bucket,link,workflow")
    return [row for row in rows if row.get("bucket") in _FAILED_BUCKETS]


def _run_ids(failures: Sequence[dict[str, str]]) -> list[str]:
    """Return the unique Actions run identifiers linked from ``failures`` in order."""
    found = (_RUN_ID.search(row.get("link", "")) for row in failures)
    return list(dict.fromkeys(match.group(1) for match in found if match))


def _settle_runs(
    host: Host, failures: Sequence[dict[str, str]], options: CheckOptions
) -> None:
    """Wait for the runs behind ``failures``; fail-fast returns while siblings still run.

    ``gh`` serves failed logs and reruns only for completed runs; all runs share
    one ``options.timeout`` budget.
    """
    deadline = host.clock() + options.timeout
    for run_id in _run_ids(failures):
        argv = ["gh", "run", "watch", run_id, "--interval", str(options.interval)]
        try:
            host.stream(argv, max(deadline - host.clock(), 0.0))
        except subprocess.TimeoutExpired:
            host.say(f"Run {run_id} is still in progress; its log may be incomplete")


def write_report(
    host: Host, *, subject: str, failures: Sequence[dict[str, str]], notes: str
) -> Path:
    """Write the failure report the repair session reads.

    Args:
        host: Process access and the report directory.
        subject: Pull request URL or local step that failed.
        failures: Failed checks with ``name``, ``workflow`` and ``link``.
        notes: Extra captured output, such as rejected commit hooks.

    Returns:
        Path of the written Markdown report.
    """
    lines = [f"# Delivery failures for {subject}", ""]
    lines += [
        f"- {row.get('workflow', '')} / {row.get('name', '')}: {row.get('link', '')}"
        for row in failures
    ]
    if notes:
        lines += ["", "## Local output", "", "```text", notes, "```"]
    for run_id in _run_ids(failures):
        result = host.capture(["gh", "run", "view", run_id, "--log-failed"])
        tail = (
            result.stdout.splitlines()[-_LOG_TAIL_LINES:]
            if result.returncode == 0
            else []
        )
        lines += [
            "",
            f"## Failed log tail for run {run_id}",
            "",
            "```text",
            *tail,
            "```",
        ]
    host.reports.mkdir(parents=True, exist_ok=True)
    # A fresh owner-only directory keeps other users and parallel runs out of it.
    report = Path(tempfile.mkdtemp(prefix=_REPORT_PREFIX, dir=host.reports))
    report /= "failures.md"
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def repair_prompt(report: Path) -> str:
    """Return the repair instruction that points the agent at ``report``."""
    return (
        f"The pull request delivery failed. Read the failure report {report} and any "
        "unresolved review comments (gh pr view --comments), find the root cause of "
        "each failure and fix it in this working tree. Edit only the files the failures "
        "implicate; do not reformat, reword or tidy anything else, and change tooling, "
        "workflow, hook, agent, dependency or repository metadata files only when a "
        "failure is in them, because those edits stop for operator approval. Run the "
        "repository's documented local checks for the files you change. Do not stage, "
        "commit, push, merge or "
        "rerun workflows: the operator reviews and stages your changes manually. "
        "Summarize what you changed when the local checks pass."
    )


def _agent_command(host: Host, agent: str) -> tuple[str, tuple[str, ...]]:
    """Return the agent name and command template; ``auto`` picks the first installed.

    Raises:
        DeliveryError: The agent is unknown or not installed.
    """
    names = list(AGENTS) if agent == _AUTO else [agent]
    for name in names:
        template = AGENTS.get(name)
        if template is not None and host.which(template[0]) is not None:
            return name, template
    message = f"repair agent {agent!r} is not available; use --agent {_MANUAL}"
    raise DeliveryError(message)


def repair(host: Host, *, report: Path, agent: str) -> None:
    """Open a supervised repair session, or wait for a manual fix.

    Args:
        host: Process and terminal access.
        report: Failure report the session reads.
        agent: Name from ``AGENTS``, ``auto`` or ``manual``.
    """
    prompt = repair_prompt(report)
    if agent == _MANUAL:
        host.say(prompt)
        _confirm(host, "Continue after fixing the working tree?")
        return
    name, template = _agent_command(host, agent)
    values = {"{reports}": str(report.parent), "{prompt}": prompt}
    code = host.stream([values.get(part, part) for part in template], None)
    if code != 0:
        host.say(f"{name} exited with {code}; reviewing the working tree anyway")


def _status_paths(host: Host) -> list[str]:
    """Return changed and untracked paths from ``git status``; renames give the new path."""
    entries = _output(
        host,
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        strip=False,
    )
    paths: list[str] = []
    parts = iter(entries.split("\0"))
    for entry in parts:
        if not entry:
            continue
        paths.append(entry[_STATUS_PREFIX:])
        if _RENAME_CODES & set(entry[: _STATUS_PREFIX - 1]):
            next(parts, None)
    return paths


def fingerprint(host: Host) -> dict[str, str]:
    """Return a content digest per changed path; deleted files map to ``deleted``."""
    root = _root(host)
    digests: dict[str, str] = {}
    for path in _status_paths(host):
        target = root / path
        digests[path] = (
            hashlib.sha256(target.read_bytes()).hexdigest()
            if target.is_file()
            else "deleted"
        )
    return digests


def changed_since(host: Host, before: dict[str, str]) -> list[str]:
    """Return changed paths the operator can review against ``before``, sorted.

    A path that left ``git status`` was either reverted, which Git can stage, or
    was untracked and deleted, which it cannot; only the former is returned.
    """
    after = fingerprint(host)
    root = _root(host)
    reverted = [path for path in before if path not in after and (root / path).exists()]
    return sorted(
        {
            *reverted,
            *(path for path, digest in after.items() if before.get(path) != digest),
        }
    )


def _rerun(host: Host, failures: Sequence[dict[str, str]]) -> bool:
    """Offer to rerun the failed jobs unchanged; return whether any rerun started."""
    run_ids = _run_ids(failures)
    if not run_ids or not host.ask(
        "No files changed. Rerun the failed jobs as a flake?"
    ):
        return False
    started = [
        host.stream(["gh", "run", "rerun", run_id, "--failed"], None) == 0
        for run_id in run_ids
    ]
    host.sleep(_RERUN_SETTLE_SECONDS)
    return any(started)


def _ensure_mergeable(
    host: Host, pull_request: PullRequest, options: MergeOptions
) -> None:
    """Mark a draft ready after confirmation and require green checks unless auto-merging."""
    number = str(pull_request.number)
    if pull_request.draft:
        _confirm(host, f"#{number} is a draft. Mark it ready for review?")
        _output(host, ["gh", "pr", "ready", number])
    gate = ["gh", "pr", "checks", number, *(["--required"] if options.required else [])]
    if not options.auto and host.capture(gate).returncode != 0:
        message = f"checks on #{number} are not green; run checks or repair first"
        raise DeliveryError(message)


def merge(
    host: Host,
    options: MergeOptions,
    *,
    expected_head: str | None = None,
    expected_number: int | None = None,
    confirm: bool = True,
) -> Exit:
    """Squash-merge the current branch's pull request at its checked head.

    Args:
        host: Process and terminal access.
        options: Administrator bypass, auto-merge and branch deletion choices.
        expected_head: Commit whose checks were watched; the merge refuses any
            other head.
        expected_number: Pull request whose checks were watched.
        confirm: Whether the merge itself still needs operator confirmation.

    Returns:
        ``OK`` once merged or queued for auto-merge; ``FAILED`` when the merge
        landed but local changes block switching to the base.

    Raises:
        DeliveryError: The title is not conventional, the head moved, checks are
            not green, or a command failed.
    """
    pull_request = _current_pull_request(host, number=expected_number)
    if expected_head is not None and pull_request.head != expected_head:
        message = (
            f"#{pull_request.number} moved from {expected_head[:_SHORT_SHA]} to "
            f"{pull_request.head[:_SHORT_SHA]} after its checks were watched; rerun"
        )
        raise DeliveryError(message)
    _require_conventional(pull_request.title)
    _ensure_mergeable(host, pull_request, options)
    number = str(pull_request.number)
    head = pull_request.head[:_SHORT_SHA]
    if confirm:
        _confirm(host, f"Squash-merge #{number} '{pull_request.title}' at {head}?")
    argv = [
        "gh",
        "pr",
        "merge",
        number,
        "--squash",
        "--match-head-commit",
        pull_request.head,
    ]
    flags = {"--admin": options.admin, "--auto": options.auto}
    argv += [flag for flag, enabled in flags.items() if enabled]
    if host.stream(argv, None) != 0:
        state = host.capture(
            ["gh", "pr", "view", number, "--json", "state", "--jq", ".state"]
        )
        if state.returncode != 0 or state.stdout.strip() != "MERGED":
            message = f"gh pr merge failed for #{number}"
            raise DeliveryError(message)
    if options.auto:
        host.say(f"#{number} queued for auto-merge: {pull_request.url}")
        return Exit.OK
    # The helper, not gh, finishes locally so it can refuse unmerged local work.
    return _finish_merged(host, pull_request, _branch(host), options)


def _review_changes(host: Host, changed: Sequence[str], *, previous: str) -> None:
    """Wait for the operator to stage fixes, refusing an empty or unchanged index."""
    if changed:
        host.say(
            "Changed by the repair session:\n"
            + "\n".join(f"  {path}" for path in changed)
        )
    _confirm(
        host,
        "Review and stage the intended fixes yourself in another terminal. "
        "Continue with the staged changes?",
    )
    current = _index_snapshot(host)
    if not current or current == previous:
        message = "no new fixes staged; review the changes, stage fixes and rerun"
        raise DeliveryError(message)


@dataclass(frozen=True, kw_only=True, slots=True)
class _Round:
    """Outcome of one publish-and-check round.

    Attributes:
        outcome: Final exit status, or ``None`` when a repair should follow.
        report: Failure report for the repair session.
        failures: Failed checks, empty for local hook failures.
        next_step: Publish options that keep the pending commit message.
        carried: Paths confirmed for a commit the hooks rejected.
    """

    outcome: Exit | None
    report: Path | None = None
    failures: tuple[dict[str, str], ...] = ()
    next_step: PublishOptions
    carried: frozenset[str] = frozenset()


def _finish(host: Host, number: int, head: str, options: LoopOptions) -> Exit:
    """Merge green pull request ``number`` at the watched ``head`` when confirmed."""
    if options.ask_merge and not host.ask(
        f"Checks on #{number} passed at {head[:_SHORT_SHA]}. Squash-merge it now?"
    ):
        return Exit.OK
    return merge(
        host,
        options.merge,
        expected_head=head,
        expected_number=number,
        confirm=not options.ask_merge,
    )


def _watch(host: Host, number: int, options: CheckOptions) -> tuple[str, Exit]:
    """Watch the checks of the local ``HEAD`` on pull request ``number``.

    Returns:
        The watched head and the check outcome; ``PENDING`` when GitHub does not
        show the local head or the head moved while the checks ran.
    """
    head = _await_head(host, number, options)
    if head is None:
        return "", Exit.PENDING
    status = wait_for_checks(host, number, options)
    if _pr_head(host, number) != head:
        host.say(f"#{number} moved while its checks ran; rerun to watch the new head")
        return head, Exit.PENDING
    return head, status


def _round(host: Host, step: PublishOptions, options: LoopOptions) -> _Round:
    """Publish once and wait for checks; return a final outcome or what to repair."""
    try:
        published = publish(host, step)
    except CommitError as error:
        report = write_report(
            host, subject="local commit hooks", failures=(), notes=error.output
        )
        return _Round(
            outcome=None,
            report=report,
            next_step=replace(step, message=error.message),
            carried=error.staged,
        )
    # Once the pull request exists, every later commit is a repair commit.
    step = replace(step, message=options.fix_message)
    number = published.pull_request.number
    if published.pull_request.draft:
        host.say(f"#{number} is a draft; mark it ready for review, then rerun delivery")
        return _Round(outcome=Exit.PENDING, next_step=step)
    head, status = _watch(host, number, options.checks)
    if status is Exit.OK:
        return _Round(outcome=_finish(host, number, head, options), next_step=step)
    if status is not Exit.FAILED:
        return _Round(outcome=status, next_step=step)
    _settle_runs(host, failing_checks(host, number), options.checks)
    failures = tuple(failing_checks(host, number))
    if not failures:
        # gh also exits 1 on API, network or authentication errors.
        message = (
            f"checks on #{number} did not pass but none is listed as failed; "
            "check gh auth status and the pull request, then rerun"
        )
        raise DeliveryError(message)
    report = write_report(
        host, subject=published.pull_request.url, failures=failures, notes=""
    )
    return _Round(outcome=None, report=report, failures=failures, next_step=step)


def _repair_round(host: Host, result: _Round, agent: str) -> tuple[str, ...] | None:
    """Run one repair; return the paths to commit, or ``None`` when nothing can continue."""
    if result.report is None:
        return None
    before = fingerprint(host)
    previous = _index_snapshot(host)
    repair(host, report=result.report, agent=agent)
    paths = tuple(changed_since(host, before))
    if paths or result.carried:
        _review_changes(host, paths, previous=previous)
    elif not _rerun(host, result.failures):
        host.say("Nothing changed and no rerun started; stopping")
        return None
    return paths


def _topic_name(message: str) -> str:
    """Return a topic branch name such as ``fix/handle-empty-input`` for ``message``."""
    match = _CONVENTIONAL.fullmatch(message.splitlines()[0])
    if match is None:
        message = f"not a Conventional Commit subject: {message!r}"
        raise DeliveryError(message)
    words = _SLUG_SEPARATORS.sub("-", match["summary"].lower()).strip("-")
    return f"{match['type']}/{words[:_SLUG_LENGTH].rstrip('-') or 'change'}"


def _leave_base(host: Host, branch: str, step: PublishOptions) -> PublishOptions | None:
    """Move staged work on ``branch`` to a new topic branch; ``None`` when clean.

    Raises:
        DeliveryError: ``branch`` holds commits its ``origin`` copy lacks; they
            are never moved or discarded automatically.
    """
    ahead = ["git", "rev-list", "--count", f"origin/{branch}..HEAD"]
    if _output(host, ahead) != "0":
        message = (
            f"{branch} has commits that origin/{branch} lacks; move them to a topic "
            "branch yourself, then rerun"
        )
        raise DeliveryError(message)
    if not _ready_to_commit(host):
        host.say(f"Nothing to deliver: {branch} has no local changes")
        return None
    text = _message(host, step.message)
    topic = _topic_name(text)
    _confirm(host, f"Move the local changes on {branch} to a new branch {topic}?")
    _output(host, ["git", "switch", "--create", topic])
    return replace(step, message=text)


def _finish_merged(
    host: Host, pull_request: PullRequest, branch: str, options: MergeOptions
) -> Exit:
    """Finish locally after ``pull_request`` merged: switch, fast-forward, clean up."""
    host.say(f"#{pull_request.number} merged: {pull_request.url}")
    if options.auto or not options.delete_branch:
        return Exit.OK
    if _status_paths(host):
        host.say(f"Stash the local changes on {branch}, then rerun delivery")
        return Exit.FAILED
    _fetch_commit(host, pull_request.head)
    carried = ["git", "merge-base", "--is-ancestor", branch, pull_request.head]
    if host.capture(carried).returncode != 0:
        message = (
            f"{branch} has commits #{pull_request.number} did not merge; move them "
            f"to a branch from origin/{pull_request.base} before cleaning up"
        )
        raise DeliveryError(message)
    base = pull_request.base
    _confirm(
        host,
        f"Switch to {base}, fast-forward it and delete {branch} locally and, "
        "if it still points at the merged head, on origin?",
    )
    _output(host, ["git", "switch", base])
    if host.stream(["git", "pull", "--ff-only", "origin", base], None) != 0:
        message = f"{base} cannot fast-forward; it has commits origin/{base} lacks"
        raise DeliveryError(message)
    # A squash merge is not an ancestor of the branch, so the safe delete refuses.
    _output(host, ["git", "branch", "--delete", "--force", branch])
    remote = host.capture(["git", "ls-remote", "origin", f"refs/heads/{branch}"])
    if remote.stdout.split()[:1] == [pull_request.head]:
        _output(host, ["git", "push", "origin", "--delete", branch])
    return Exit.OK


def _resume(host: Host, options: LoopOptions) -> PublishOptions | Exit:
    """Return the first publish step for where the work is, or a final outcome.

    Work on the base branch moves to a new topic branch; a branch whose pull
    request already merged only needs the local finish.
    """
    step = options.publish
    branch = _branch(host)
    default = _base(host, None)
    base = step.base or default
    if branch in {base, default}:
        moved = _leave_base(host, branch, step)
        return Exit.OK if moved is None else moved
    merged = merged_pull_request(host, branch, base)
    if merged is not None:
        return _finish_merged(host, merged, branch, options.merge)
    return step


def loop(host: Host, options: LoopOptions) -> Exit:
    """Publish, watch, repair and republish until checks pass or attempts run out.

    Args:
        host: Process and terminal access.
        options: First publish, check, merge and repair choices and the attempt bound.

    Returns:
        ``OK`` on green checks (merged when requested) or when nothing is left
        to deliver, ``PENDING`` at the deadline and ``FAILED`` once the attempt
        budget is spent.
    """
    step = _resume(host, options)
    if isinstance(step, Exit):
        return step
    report = None
    for attempt in range(1, options.attempts + 1):
        host.say(f"Delivery attempt {attempt} of {options.attempts}")
        result = _round(host, step, options)
        if result.outcome is not None:
            return result.outcome
        report = result.report
        if attempt == options.attempts:
            break
        paths = _repair_round(host, result, options.agent)
        if paths is None:
            return Exit.FAILED
        step = replace(result.next_step, allowed=result.carried | frozenset(paths))
    host.say(f"Checks still fail after {options.attempts} attempts; see {report}")
    return Exit.FAILED


def _unpushed(host: Host) -> str:
    """Return how many local commits the upstream lacks, or a note without upstream."""
    if host.capture(["git", "rev-parse", "--abbrev-ref", "@{upstream}"]).returncode:
        return "no upstream yet (the first run pushes the branch)"
    return _output(host, ["git", "rev-list", "--count", "@{upstream}..HEAD"])


def _repair_agent(host: Host) -> str:
    """Return the repair agent ``--agent auto`` would choose."""
    return next(
        (name for name, argv in AGENTS.items() if host.which(argv[0]) is not None),
        f"none installed (repairs fall back to --agent {_MANUAL})",
    )


def _no_open_pull_request(host: Host, branch: str, base: str) -> str:
    """Return the status line for a branch without an open pull request."""
    if branch == base:
        return "pull request: none (the delivery loop opens one from the topic branch)"
    try:
        merged = merged_pull_request(host, branch, base, fetch=False)
    except DeliveryError as error:
        return f"pull request: {error}"
    if merged is not None:
        return (
            f"pull request: #{merged.number} merged {merged.url}; rerun delivery "
            f"to switch to {base} and delete {branch}"
        )
    return "pull request: none open (the delivery loop opens one)"


def status(host: Host) -> Exit:
    """Print a read-only preflight and checks; ``OK`` green or no PR, ``PENDING`` running."""
    branch = _branch(host)
    base = _base(host, None)
    template = _template(_root(host))
    staged = "some" if _has_staged(host) else "none"
    lines = [
        f"branch: {branch} -> {base}",
        f"local changes: {len(_status_paths(host))} path(s), {staged} staged",
        f"unpushed commits: {_unpushed(host)}",
        f"pull request template: {template or 'none (the body lists the commits)'}",
        f"repair agent: {_repair_agent(host)}",
    ]
    if branch == base:
        lines.append(
            f"on {base}: the delivery loop moves local changes to a new topic branch "
            "once you stage the intended changes"
        )
    pull_request = find_pull_request(host, branch)
    if pull_request is None:
        lines.append(_no_open_pull_request(host, branch, base))
        host.say("\n".join(lines))
        return Exit.OK
    lines.append(
        f"pull request: #{pull_request.number} {pull_request.title} "
        f"{pull_request.url}{' (draft)' if pull_request.draft else ''}"
    )
    host.say("\n".join(lines))
    code = host.stream(["gh", "pr", "checks", str(pull_request.number)], None)
    outcomes = {0: Exit.OK, _GH_CHECKS_PENDING: Exit.PENDING}
    if code in outcomes:
        return outcomes[code]
    probe = host.capture(
        ["gh", "pr", "checks", str(pull_request.number), "--json", "name"]
    )
    no_checks = _NO_CHECKS in f"{probe.stderr}{probe.stdout}"
    return Exit.PENDING if no_checks else Exit.FAILED


# Captured commands must never wait on an invisible credential or editor prompt.
_NO_PROMPTS = {
    "GIT_TERMINAL_PROMPT": "0",
    "GH_PROMPT_DISABLED": "1",
    "GIT_OPTIONAL_LOCKS": "0",
}


def _capture(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run ``argv`` with captured UTF-8 output; raise ``DeliveryError`` on timeout."""
    command = [shutil.which(argv[0]) or argv[0], *argv[1:]]
    try:
        return subprocess.run(  # noqa: S603 - resolved executable, argument list, no shell
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=_CAPTURE_TIMEOUT_SECONDS,
            env={**os.environ, **_NO_PROMPTS},
        )
    except subprocess.TimeoutExpired as error:
        message = f"{' '.join(argv[:_COMMAND_WORDS])} did not finish in time"
        raise DeliveryError(message) from error


def _stream(argv: Sequence[str], timeout: float | None) -> int:
    """Run ``argv`` attached to the terminal and return its exit code."""
    command = [shutil.which(argv[0]) or argv[0], *argv[1:]]
    return subprocess.run(command, check=False, timeout=timeout).returncode  # noqa: S603 - resolved executable, argument list, no shell


def _prompt(question: str) -> str:
    """Return the operator's answer; raise ``DeliveryError`` without a terminal."""
    if not sys.stdin.isatty():
        message = "this step needs an interactive terminal; run this helper yourself"
        raise DeliveryError(message)
    return input(question)


def _ask(question: str) -> bool:
    """Return whether the operator answered yes; raise ``DeliveryError`` without a terminal."""
    return _prompt(f"{question} [y/N] ").strip().casefold() in _YES


def _say(text: str) -> None:
    """Write ``text`` to standard output when it is not empty."""
    if text:
        sys.stdout.write(f"{text}\n")
        sys.stdout.flush()


def _parser() -> argparse.ArgumentParser:
    """Return the command-line parser."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status", help="read-only preflight and check summary")
    publish_parser = commands.add_parser(
        "publish", help="commit staged changes, push and open the pull request"
    )
    checks_parser = commands.add_parser(
        "checks", help="wait for the pull request checks"
    )
    repair_parser = commands.add_parser(
        "repair", help="hand the failing checks to a repair session"
    )
    merge_parser = commands.add_parser("merge", help="squash-merge the pull request")
    loop_parser = commands.add_parser(
        "loop", help="publish, watch, repair and optionally merge"
    )
    for sub in (publish_parser, loop_parser):
        sub.add_argument(
            "-m", "--message", help="Conventional Commit message for staged changes"
        )
        sub.add_argument(
            "--title", help="pull request title (default: last commit subject)"
        )
        sub.add_argument(
            "--base", help="target branch (default: repository default branch)"
        )
        sub.add_argument(
            "--draft", action="store_true", help="open a new pull request as a draft"
        )
        sub.add_argument(
            "--body-file",
            type=Path,
            help="filled-in pull request body (default: edit the repository template)",
        )
    for sub in (checks_parser, loop_parser):
        sub.add_argument(
            "--timeout", type=int, default=_DEFAULT_TIMEOUT_MINUTES, help="minutes"
        )
        sub.add_argument(
            "--interval", type=int, default=_DEFAULT_INTERVAL_SECONDS, help="seconds"
        )
        sub.add_argument(
            "--required", action="store_true", help="wait for required checks only"
        )
    for sub in (repair_parser, loop_parser):
        sub.add_argument(
            "--agent",
            choices=[_AUTO, *AGENTS, _MANUAL],
            default=_AUTO,
            help="repair session (default: the first installed coding agent)",
        )
    for sub in (merge_parser, loop_parser):
        mode = sub.add_mutually_exclusive_group()
        mode.add_argument(
            "--admin", action="store_true", help="bypass review as an administrator"
        )
        mode.add_argument(
            "--auto", action="store_true", help="enable auto-merge instead"
        )
    merge_parser.add_argument(
        "--delete-branch", action="store_true", help="delete the branch after merging"
    )
    loop_parser.add_argument(
        "--keep-branch",
        action="store_true",
        help="keep the branch after merging (default: delete it and switch to the base)",
    )
    loop_parser.add_argument(
        "--merge",
        action="store_true",
        help="go straight to the squash-merge confirmation after green checks",
    )
    loop_parser.add_argument("--attempts", type=int, default=_DEFAULT_ATTEMPTS)
    loop_parser.add_argument("--fix-message", default=_FIX_MESSAGE)
    merge_parser.add_argument(
        "--required", action="store_true", help="require only required checks"
    )
    return parser


def _publish_options(arguments: argparse.Namespace) -> PublishOptions:
    """Return publish options from ``arguments``; reject non-conventional text.

    The message and title are checked here so a bad value fails before any commit.
    """
    for text in (arguments.message, arguments.title):
        if text:
            _require_conventional(text)
    return PublishOptions(
        message=arguments.message,
        title=arguments.title,
        base=arguments.base,
        draft=arguments.draft,
        body_file=arguments.body_file,
    )


def _check_options(arguments: argparse.Namespace) -> CheckOptions:
    """Return check options from ``arguments``; raise ``DeliveryError`` for values below 1."""
    if arguments.timeout < 1 or arguments.interval < 1:
        message = "--timeout and --interval must be at least 1"
        raise DeliveryError(message)
    return CheckOptions(
        timeout=arguments.timeout * _SECONDS_PER_MINUTE,
        interval=arguments.interval,
        required=arguments.required,
    )


def _merge_options(arguments: argparse.Namespace) -> MergeOptions:
    """Return merge options from parsed ``arguments``; ``loop`` deletes unless kept."""
    delete_branch = getattr(arguments, "delete_branch", False) or not getattr(
        arguments, "keep_branch", True
    )
    return MergeOptions(
        admin=arguments.admin,
        auto=arguments.auto,
        delete_branch=delete_branch,
        required=arguments.required,
    )


def _run_status(host: Host, _arguments: argparse.Namespace) -> Exit:
    """Run the ``status`` subcommand."""
    return status(host)


def _run_publish(host: Host, arguments: argparse.Namespace) -> Exit:
    """Run the ``publish`` subcommand."""
    publish(host, _publish_options(arguments))
    return Exit.OK


def _run_checks(host: Host, arguments: argparse.Namespace) -> Exit:
    """Run the ``checks`` subcommand."""
    return wait_for_checks(
        host, _current_pull_request(host).number, _check_options(arguments)
    )


def _run_repair(host: Host, arguments: argparse.Namespace) -> Exit:
    """Run the ``repair`` subcommand."""
    number = _current_pull_request(host).number
    _settle_runs(host, failing_checks(host, number), CheckOptions())
    failures = failing_checks(host, number)
    if not failures:
        message = f"no failed checks on #{number}; run the checks step first"
        raise DeliveryError(message)
    report = write_report(host, subject=f"#{number}", failures=failures, notes="")
    repair(host, report=report, agent=arguments.agent)
    return Exit.OK


def _run_merge(host: Host, arguments: argparse.Namespace) -> Exit:
    """Run the ``merge`` subcommand."""
    return merge(host, _merge_options(arguments))


def _run_loop(host: Host, arguments: argparse.Namespace) -> Exit:
    """Run the ``loop`` subcommand; raise ``DeliveryError`` for a non-positive attempt count."""
    if arguments.attempts < 1:
        message = "--attempts must be at least 1"
        raise DeliveryError(message)
    _require_conventional(arguments.fix_message)
    options = LoopOptions(
        publish=_publish_options(arguments),
        checks=_check_options(arguments),
        merge=_merge_options(arguments),
        ask_merge=not arguments.merge,
        agent=arguments.agent,
        attempts=arguments.attempts,
        fix_message=arguments.fix_message,
    )
    return loop(host, options)


_COMMANDS = {
    "status": _run_status,
    "publish": _run_publish,
    "checks": _run_checks,
    "repair": _run_repair,
    "merge": _run_merge,
    "loop": _run_loop,
}


def run(host: Host, arguments: argparse.Namespace) -> Exit:
    """Dispatch one parsed subcommand.

    Args:
        host: Process and terminal access.
        arguments: Parsed command line.

    Returns:
        The subcommand's exit status.
    """
    return _COMMANDS[arguments.command](host, arguments)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line and return the process exit status."""
    words = list(sys.argv[1:] if argv is None else argv)
    if not words or words[0] not in {*_COMMANDS, "-h", "--help"}:
        words.insert(0, "loop")
    arguments = _parser().parse_args(words)
    if arguments.command in _MUTATING_COMMANDS and not sys.stdin.isatty():
        sys.stderr.write(
            f"error: {arguments.command} needs an interactive terminal; "
            "run this helper yourself\n"
        )
        return int(Exit.USAGE)
    host = Host(capture=_capture, stream=_stream, ask=_ask, prompt=_prompt, say=_say)
    try:
        return int(run(host, arguments))
    except DeliveryError as error:
        sys.stderr.write(f"error: {error}\n")
    except OSError as error:
        detail = f"{error.filename or ''} {error.strerror}".strip()
        sys.stderr.write(f"error: {detail}\n")
    except KeyboardInterrupt:
        sys.stderr.write("interrupted\n")
    return int(Exit.FAILED)


if __name__ == "__main__":
    sys.exit(main())
