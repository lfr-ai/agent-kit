"""The operator pull-request delivery helper refuses unsafe steps and bounds its loop."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
import io
import json
from pathlib import Path
import runpy
import subprocess

import pytest

_ASSET = (
    Path(__file__).resolve().parents[2]
    / "packages/shared/.apm/skills/kit-repository-setup/assets/pr_delivery.py"
)
_HELPER = runpy.run_path(str(_ASSET))
_EXIT = _HELPER["Exit"]
_ERROR = _HELPER["DeliveryError"]
_PR_ROW = {
    "number": 7,
    "url": "https://github.com/o/r/pull/7",
    "headRefOid": "a" * 40,
    "title": "fix(hooks): resolve failures",
    "isDraft": False,
    "isCrossRepository": False,
    "baseRefName": "main",
}
_PR_LIST = (
    "gh pr list --head fix/hooks --state open --json "
    "number,url,headRefOid,title,isDraft,isCrossRepository,baseRefName"
)
_HEAD_QUERY = "gh pr view 7 --json headRefOid --jq .headRefOid"
_CACHED_DIFF = ("diff", "--cached")
_CACHED_QUIET = (*_CACHED_DIFF, "--quiet")
_CACHED_NAMES = (*_CACHED_DIFF, "--name-only", "-z")
_CACHED_RAW = (*_CACHED_DIFF, "--raw", "--no-abbrev", "-z")
_MESSAGE = "fix: x"
_COMMIT = ("commit", "--message", _MESSAGE)
_HOOK_OUTPUT = "ruff-format....Failed"
_WATCH = "gh pr checks 7 --watch"
_OID_LENGTH = 40


@dataclass(kw_only=True, slots=True)
class _Fake:
    """Scripted process host that records every command."""

    root: Path
    replies: dict[str | tuple[str, ...], list[tuple[int, str]]] = field(
        default_factory=dict
    )
    streams: dict[str, list[int | Exception]] = field(default_factory=dict)
    answers: list[bool] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    typed: list[str] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    index_writes: list[tuple[str, ...]] = field(default_factory=list)
    missing: set[str] = field(default_factory=set)
    edit: str | None = None
    on_repair: Callable[[], None] | None = None
    on_review: Callable[[], None] | None = None
    now: float = 0.0

    def reply(self, command: str | tuple[str, ...], *results: tuple[int, str]) -> None:
        """Script a full command string or a subcommand with exact arguments."""
        self.replies[command] = list(results)

    def _record(self, argv: Sequence[str]) -> str:
        args = tuple(argv[1:])
        if args and args[0] in {"add", "commit"}:
            self.index_writes.append(args)
        command = " ".join(argv)
        self.calls.append(command)
        return command

    def capture(self, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        command = self._record(argv)
        queue = self.replies.get(tuple(argv[1:]), self.replies.get(command, []))
        code, stdout = (
            (queue.pop(0) if len(queue) > 1 else queue[0]) if queue else (0, "")
        )
        return subprocess.CompletedProcess(argv, code, stdout, "")

    def stream(self, argv: Sequence[str], _timeout: float | None) -> int:
        command = self._record(argv)
        if argv[0] == "editor" and self.edit is not None:
            Path(argv[-1]).write_text(self.edit, encoding="utf-8")
        if argv[0] == "copilot" and self.on_repair is not None:
            self.on_repair()
        for prefix, queue in self.streams.items():
            if command.startswith(prefix) and queue:
                result = queue.pop(0) if len(queue) > 1 else queue[0]
                if isinstance(result, Exception):
                    raise result
                return result
        return 0

    def _review(self) -> None:
        if self.on_review is not None:
            self.on_review()
            self.on_review = None

    def ask(self, question: str) -> bool:
        self.questions.append(question)
        answer = self.answers.pop(0) if self.answers else True
        if answer:
            self._review()
        return answer

    def prompt(self, _question: str) -> str:
        self._review()
        return self.typed.pop(0) if self.typed else ""

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def host(self) -> object:
        return _HELPER["Host"](
            capture=self.capture,
            stream=self.stream,
            ask=self.ask,
            prompt=self.prompt,
            say=lambda _text: None,
            sleep=self.sleep,
            clock=lambda: self.now,
            which=lambda name: None if name in self.missing else name,
            reports=self.root / "reports",
        )


def _fake(tmp_path: Path, *, branch: str = "fix/hooks") -> _Fake:
    fake = _Fake(root=tmp_path)
    fake.reply("git branch --show-current", (0, branch))
    fake.reply(
        "gh repo view --json defaultBranchRef --jq .defaultBranchRef.name", (0, "main")
    )
    fake.reply("git rev-parse --show-toplevel", (0, str(tmp_path)))
    fake.reply("git rev-parse --abbrev-ref @{upstream}", (0, "origin/fix/hooks"))
    fake.reply("git rev-list --count @{upstream}..HEAD", (0, "0"))
    fake.reply(_PR_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply("git rev-parse HEAD", (0, "a" * 40))
    fake.reply(_HEAD_QUERY, (0, "a" * 40))
    fake.reply("gh pr checks 7 --json name", (0, json.dumps([{"name": "ci"}])))
    return fake


def _publish(**values: object) -> object:
    return _HELPER["PublishOptions"](**values)


@pytest.mark.parametrize("command", ["publish", "loop"])
@pytest.mark.parametrize(
    "selection",
    [["a.py"], ["--all"]],
    ids=["path", "all"],
)
def test_staging_arguments_are_usage_errors_before_any_command(
    tmp_path: Path, command: str, selection: list[str]
) -> None:
    fake = _fake(tmp_path)
    parser = _HELPER["_parser"]()
    with pytest.raises(SystemExit) as usage:
        _HELPER["run"](fake.host(), parser.parse_args([command, *selection]))
    assert usage.value.code == _EXIT.USAGE
    assert fake.calls == []


@pytest.mark.parametrize(
    ("command", "branch", "change"),
    [
        ("publish", "fix/hooks", " M a.py"),
        ("loop", "fix/hooks", "?? new.py"),
        ("loop", "main", " M a.py"),
    ],
)
def test_dirty_worktree_requires_staging_before_branch_push_or_merge(
    tmp_path: Path, command: str, branch: str, change: str
) -> None:
    fake = _fake(tmp_path, branch=branch)
    fake.reply(("rev-list", "--count", "origin/main..HEAD"), (0, "0"))
    fake.reply(("rev-list", "--count", "@{upstream}..HEAD"), (0, "1"))
    fake.reply(_CACHED_QUIET, (0, ""))
    fake.reply(_STATUS, (0, f"{change}\0"))
    arguments = _HELPER["_parser"]().parse_args([command, "-m", _MESSAGE])
    with pytest.raises(_ERROR, match=r"(?i)stage"):
        _HELPER["run"](fake.host(), arguments)
    assert fake.index_writes == []
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_publish_commits_only_the_index_even_with_partial_edits(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    _cached_index(fake, "a[1].py", blob="b")
    fake.reply(_STATUS, (0, "MM a[1].py\0?? mine.py\0"))
    message = "feat(api): add delivery"
    fake.typed = [message]
    published = _HELPER["publish"](fake.host(), _publish())
    assert published.committed
    assert fake.index_writes == [("commit", "--message", message)]
    (confirmation,) = fake.questions
    assert "a[1].py" in confirmation
    assert "mine.py" not in confirmation
    assert message in confirmation


def test_publish_stops_if_the_staged_blob_changes_at_confirmation(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    _cached_index(fake, "a.py", blob="b")
    fake.on_review = lambda: _cached_index(fake, "a.py", blob="c")
    with pytest.raises(_ERROR, match="index changed"):
        _HELPER["publish"](fake.host(), _publish(message=_MESSAGE))
    assert fake.index_writes == []
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_rejected_commit_reports_the_first_hook_failure_without_retry(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply(_CACHED_QUIET, (1, ""))
    fake.reply(_CACHED_NAMES, (0, "a.py\0b.md\0"))
    fake.reply(_COMMIT, (1, _HOOK_OUTPUT), (0, ""))
    with pytest.raises(_HELPER["CommitError"]) as caught:
        _HELPER["publish"](fake.host(), _publish(message=_MESSAGE))
    assert caught.value.output == _HOOK_OUTPUT
    assert fake.index_writes == [_COMMIT]
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_publish_refuses_the_default_branch(tmp_path: Path) -> None:
    fake = _fake(tmp_path, branch="main")
    fake.reply(_CACHED_QUIET, (1, ""))
    with pytest.raises(_ERROR, match="refusing to publish from main"):
        _HELPER["publish"](fake.host(), _publish(message=_MESSAGE))
    with pytest.raises(_ERROR, match="refusing to publish from main"):
        _HELPER["publish"](fake.host(), _publish(message=_MESSAGE, base="release"))
    assert fake.index_writes == []
    assert not any(call.startswith("git add") for call in fake.calls)


@pytest.mark.parametrize("allowed", [None, frozenset({"a.py"})])
def test_publish_commits_only_after_confirmation(
    tmp_path: Path, allowed: frozenset[str] | None
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git diff --cached --quiet", (1, ""))
    fake.reply(_CACHED_NAMES, (0, "a.py\0"))
    fake.answers = [False]
    with pytest.raises(_ERROR, match="cancelled"):
        _HELPER["publish"](fake.host(), _publish(message=_MESSAGE, allowed=allowed))
    assert fake.index_writes == []
    assert not any(call.startswith(_WRITES) for call in fake.calls)
    assert not any(call.startswith("git commit") for call in fake.calls)


def test_fork_pull_requests_with_the_same_branch_name_are_ignored(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fork = {**_PR_ROW, "number": 9, "isCrossRepository": True}
    fake.reply(_PR_LIST, (0, json.dumps([fork])))
    assert _HELPER["find_pull_request"](fake.host(), "fix/hooks") is None
    fake.reply(_PR_LIST, (0, json.dumps([fork, _PR_ROW])))
    assert _HELPER["find_pull_request"](fake.host(), "fix/hooks").number == 7


def test_loop_uses_the_requested_base_and_merges_the_watched_pull_request(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    release = {**_PR_ROW, "number": 9, "baseRefName": "release"}
    fake.reply(_PR_LIST, (0, json.dumps([release, _PR_ROW])))
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.OK
    assert fake.index_writes == []
    assert _HEAD_QUERY in fake.calls
    assert [
        call.partition(" --match-head-commit")[0].split()[-2]
        for call in fake.calls
        if " --match-head-commit" in call
    ] == ["7"]


def test_loop_stops_at_a_draft_instead_of_waiting_for_checks(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply(_PR_LIST, (0, json.dumps([{**_PR_ROW, "isDraft": True}])))
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.PENDING
    assert not any("--watch" in call for call in fake.calls)


@pytest.mark.parametrize(
    ("message", "match"),
    [(None, "need a commit message"), ("update stuff", "Conventional")],
)
def test_publish_requires_a_conventional_message_for_staged_work(
    tmp_path: Path, message: str | None, match: str
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git diff --cached --quiet", (1, ""))
    with pytest.raises(_ERROR, match=match):
        _HELPER["publish"](fake.host(), _publish(message=message))
    assert fake.index_writes == []
    assert not any(call.startswith("git commit") for call in fake.calls)


def test_hook_rejection_leaves_partial_edits_out_of_the_index(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply("git diff --cached --quiet", (1, ""))
    fake.reply("git diff --cached --name-only -z", (0, "a.py\0"))
    fake.reply("git diff --name-only -z", (0, "a.py\0"))
    fake.reply("git commit --message fix: x", (1, "ruff-format....Failed"))
    with pytest.raises(_HELPER["CommitError"]) as caught:
        _HELPER["publish"](fake.host(), _publish(message=_MESSAGE))
    assert caught.value.output == _HOOK_OUTPUT
    assert fake.index_writes == [_COMMIT]
    assert len(fake.questions) == 1
    assert not any(call.startswith(_WRITES) for call in fake.calls)
    assert not any(call.startswith("git add --all") for call in fake.calls)


def test_publish_reuses_the_open_pull_request_without_pushing_twice(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git rev-list --count @{upstream}..HEAD", (0, "0"))
    published = _HELPER["publish"](fake.host(), _publish())
    assert published.pull_request.number == 7
    assert (published.committed, published.pushed) == (False, False)
    assert fake.index_writes == []
    assert not any(call.startswith(("git push", "gh pr create")) for call in fake.calls)


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (0, "OK"),
        (1, "FAILED"),
        (8, "PENDING"),
        (subprocess.TimeoutExpired("gh", 1), "PENDING"),
    ],
)
def test_wait_for_checks_maps_watch_results(
    tmp_path: Path, result: int | Exception, expected: str
) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh pr checks 7 --watch"] = [result]
    options = _HELPER["CheckOptions"](timeout=60, interval=5, required=True)
    assert _HELPER["wait_for_checks"](fake.host(), 7, options) is _EXIT[expected]
    assert "gh pr checks 7 --watch --fail-fast --interval 5 --required" in fake.calls


def test_wait_for_checks_rejects_a_gh_error_instead_of_repairing(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh pr checks 7 --watch"] = [4]
    with pytest.raises(_ERROR, match="exited with 4"):
        _HELPER["wait_for_checks"](fake.host(), 7, _HELPER["CheckOptions"]())


@pytest.mark.parametrize(
    ("code", "expected"), [(0, "OK"), (8, "PENDING"), (1, "FAILED")]
)
def test_status_reports_pending_checks(
    tmp_path: Path, code: int, expected: str
) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh pr checks 7"] = [code]
    assert _HELPER["status"](fake.host()) is _EXIT[expected]


def test_wait_for_checks_reports_pending_when_no_check_registers(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply("gh pr checks 7 --json name", (1, "no checks reported on the branch"))
    options = _HELPER["CheckOptions"](timeout=600, interval=30)
    assert _HELPER["wait_for_checks"](fake.host(), 7, options) is _EXIT.PENDING
    assert not any("--watch" in call for call in fake.calls)


def test_wait_for_checks_rejects_a_failed_check_query(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply("gh pr checks 7 --json name", (4, ""))
    with pytest.raises(_ERROR, match="gh pr checks failed"):
        _HELPER["wait_for_checks"](fake.host(), 7, _HELPER["CheckOptions"]())
    assert not any("--watch" in call for call in fake.calls)


def test_wait_for_checks_watches_again_when_a_check_registers_late(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    ci = {"name": "ci"}
    fake.reply(
        "gh pr checks 7 --json name",
        (0, json.dumps([ci])),
        (0, json.dumps([ci, {"name": "CodeQL"}])),
    )
    fake.streams["gh pr checks 7 --watch"] = [0, 1]
    options = _HELPER["CheckOptions"](timeout=600, interval=5)
    assert _HELPER["wait_for_checks"](fake.host(), 7, options) is _EXIT.FAILED
    assert sum(call.startswith("gh pr checks 7 --watch") for call in fake.calls) == 2


def test_merge_squashes_pinned_to_the_checked_head(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    options = _HELPER["MergeOptions"](admin=True, delete_branch=True)
    assert _HELPER["merge"](fake.host(), options) is _EXIT.OK
    merges = [call for call in fake.calls if call.startswith("gh pr merge")]
    assert merges == [f"gh pr merge 7 --squash --match-head-commit {'a' * 40} --admin"]
    assert fake.calls.index(merges[0]) < fake.calls.index("git switch main")
    assert "git branch --delete --force fix/hooks" in fake.calls


def test_merge_keeps_a_branch_with_commits_the_pull_request_lacks(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply(f"git merge-base --is-ancestor fix/hooks {'a' * 40}", (1, ""))
    options = _HELPER["MergeOptions"](delete_branch=True)
    with pytest.raises(_ERROR, match="did not merge"):
        _HELPER["merge"](fake.host(), options)
    assert "git switch main" not in fake.calls
    assert not any(call.startswith("git branch --delete") for call in fake.calls)


def test_merge_refuses_red_checks_and_declined_confirmation(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply("gh pr checks 7", (1, ""))
    with pytest.raises(_ERROR, match="not green"):
        _HELPER["merge"](fake.host(), _HELPER["MergeOptions"]())
    fake.reply("gh pr checks 7", (0, ""))
    fake.answers = [False]
    with pytest.raises(_ERROR, match="cancelled"):
        _HELPER["merge"](fake.host(), _HELPER["MergeOptions"]())
    assert not any(call.startswith("gh pr merge") for call in fake.calls)


def test_merge_marks_a_draft_ready_only_after_confirmation(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply(_PR_LIST, (0, json.dumps([{**_PR_ROW, "isDraft": True}])))
    fake.answers = [False]
    with pytest.raises(_ERROR, match="draft"):
        _HELPER["merge"](fake.host(), _HELPER["MergeOptions"]())
    assert "gh pr ready 7" not in fake.calls
    fake.answers = [True, True]
    assert _HELPER["merge"](fake.host(), _HELPER["MergeOptions"]()) is _EXIT.OK
    ready = fake.calls.index("gh pr ready 7")
    merged = next(i for i, c in enumerate(fake.calls) if c.startswith("gh pr merge"))
    assert ready < merged


@pytest.mark.parametrize(
    ("agent", "missing", "expected"),
    [
        ("copilot", set(), "copilot -i PROMPT --add-dir DIR"),
        ("claude", set(), "claude PROMPT --add-dir DIR"),
        ("auto", {"copilot"}, "claude PROMPT --add-dir DIR"),
    ],
)
def test_repair_keeps_the_prompt_out_of_multi_value_options(
    tmp_path: Path, agent: str, missing: set[str], expected: str
) -> None:
    fake = _fake(tmp_path)
    fake.missing = missing
    report = tmp_path / "reports" / "failures.md"
    _HELPER["repair"](fake.host(), report=report, agent=agent)
    prompt = _HELPER["repair_prompt"](report)
    command = (
        fake.calls[-1].replace(prompt, "PROMPT").replace(str(report.parent), "DIR")
    )
    assert command == expected


def test_repair_rejects_a_missing_agent(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.missing = {"copilot", "claude"}
    with pytest.raises(_ERROR, match="not available"):
        _HELPER["repair"](fake.host(), report=tmp_path / "r.md", agent="auto")
    assert fake.calls == []


def test_changed_since_ignores_unchanged_local_edits_and_follows_renames(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    (tmp_path / "mine.md").write_text("operator edit", encoding="utf-8")
    (tmp_path / "new.py").write_text("old", encoding="utf-8")
    status = "git status --porcelain=v1 -z --untracked-files=all"
    fake.reply(status, (0, " M mine.md\0R  new.py\0old.py\0"))
    before = _HELPER["fingerprint"](fake.host())
    assert set(before) == {"mine.md", "new.py"}
    (tmp_path / "new.py").write_text("repaired", encoding="utf-8")
    (tmp_path / "fixed.py").write_text("added", encoding="utf-8")
    fake.reply(status, (0, " M mine.md\0R  new.py\0old.py\0?? fixed.py\0"))
    assert _HELPER["changed_since"](fake.host(), before) == ["fixed.py", "new.py"]


def _loop_options(**values: object) -> object:
    values.setdefault("publish", _publish())
    values.setdefault("merge", _HELPER["MergeOptions"]())
    return _HELPER["LoopOptions"](
        checks=_HELPER["CheckOptions"](timeout=60, interval=1),
        agent="copilot",
        **values,
    )


def _cached_index(fake: _Fake, *paths: str, blob: str) -> None:
    old = "a" * _OID_LENGTH
    new = blob * _OID_LENGTH
    raw = "".join(f":100644 100644 {old} {new} M\0{path}\0" for path in paths)
    fake.reply(_CACHED_RAW, (0, raw))
    fake.reply(_CACHED_NAMES, (0, "".join(f"{path}\0" for path in paths)))
    fake.reply(_CACHED_QUIET, (1 if paths else 0, ""))


def _repair_edits(fake: _Fake, *reviewed: str, confirm: bool = True) -> None:
    """The agent edits the working copy; only the operator changes the index."""
    path = fake.root / "a.py"
    path.write_text("original", encoding="utf-8")

    def review() -> None:
        _cached_index(fake, *reviewed, blob="c")
        fake.reply(_STATUS, (0, "".join(f"M  {name}\0" for name in reviewed)))
        fake.reply(_COMMIT, (0, ""))
        fake.answers = [confirm]

    def edit() -> None:
        path.write_text("repaired", encoding="utf-8")
        fake.reply(_STATUS, (0, " M a.py\0"))
        if reviewed:
            fake.on_review = review

    fake.on_repair = edit


def _failed_checks(tmp_path: Path) -> _Fake:
    fake = _fake(tmp_path)
    fake.streams[_WATCH] = [1, 0]
    fake.reply(
        "gh pr checks 7 --json name,bucket,link,workflow",
        (0, json.dumps([{"name": "ci", "bucket": "fail", "link": ""}])),
    )
    return fake


def _assert_repair_stopped(fake: _Fake, options: object) -> None:
    """Refuse an empty or unchanged selection after a single repair."""
    with pytest.raises(_ERROR, match="no new fixes staged"):
        _HELPER["loop"](fake.host(), options)
    assert sum(call.startswith("copilot -i ") for call in fake.calls) == 1
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_loop_stops_before_rechecking_an_unstaged_repair(tmp_path: Path) -> None:
    fake = _failed_checks(tmp_path)
    _repair_edits(fake)
    _assert_repair_stopped(fake, _loop_options(attempts=2))
    assert fake.index_writes == []
    assert sum(call.startswith(_WATCH) for call in fake.calls) == 1


def test_loop_does_not_retry_a_rejected_commit_with_the_same_index(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    _cached_index(fake, "a.py", blob="b")
    fake.reply(_STATUS, (0, "M  a.py\0"))
    fake.reply(_COMMIT, (1, _HOOK_OUTPUT))
    _repair_edits(fake)
    options = _loop_options(attempts=2, publish=_publish(message=_MESSAGE))
    _assert_repair_stopped(fake, options)
    assert fake.index_writes == [_COMMIT]
    assert not any(call.startswith(_WATCH) for call in fake.calls)
    (report,) = (tmp_path / "reports").glob("pr-delivery-*/failures.md")
    assert report.read_text(encoding="utf-8").count(_HOOK_OUTPUT) == 1


def test_loop_refuses_unrelated_files_staged_alongside_a_repair(
    tmp_path: Path,
) -> None:
    fake = _failed_checks(tmp_path)
    _repair_edits(fake, "a.py", "mine.py")
    with pytest.raises(_ERROR, match=r"mine\.py"):
        _HELPER["loop"](fake.host(), _loop_options(attempts=2))
    assert fake.index_writes == []
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_manual_staging_does_not_authorize_the_repair_commit(tmp_path: Path) -> None:
    fake = _failed_checks(tmp_path)
    _repair_edits(fake, "a.py", confirm=False)
    with pytest.raises(_ERROR, match="cancelled"):
        _HELPER["loop"](fake.host(), _loop_options(attempts=2))
    assert "a.py" in fake.questions[-1]
    assert fake.index_writes == []
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_loop_confirms_the_operator_staged_repair_with_the_requested_fix_message(
    tmp_path: Path,
) -> None:
    fake = _failed_checks(tmp_path)
    _repair_edits(fake, "a.py")
    message = "fix(ci): restore the missing check"
    arguments = _HELPER["_parser"]().parse_args(
        ["loop", "--keep-branch", "--fix-message", message]
    )
    assert _HELPER["run"](fake.host(), arguments) is _EXIT.OK
    assert fake.index_writes == [("commit", "--message", message)]
    assert any(message in q and "a.py" in q for q in fake.questions)
    assert sum(call.startswith(_WATCH) for call in fake.calls) == 2


def test_loop_stops_when_the_repair_changes_nothing_and_no_rerun_starts(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh pr checks 7 --watch"] = [1]
    failing = [{"name": "ci", "bucket": "fail", "link": ""}]
    fake.reply(
        "gh pr checks 7 --json name,bucket,link,workflow", (0, json.dumps(failing))
    )
    fake.answers = [False]
    assert _HELPER["loop"](fake.host(), _loop_options(attempts=3)) is _EXIT.FAILED
    assert sum(call.startswith("copilot -i ") for call in fake.calls) == 1
    assert not any(call.startswith("gh run rerun") for call in fake.calls)


def test_loop_does_not_repair_a_failure_gh_lists_no_check_for(
    tmp_path: Path,
) -> None:
    """``gh pr checks`` also exits 1 on API or authentication errors."""
    fake = _fake(tmp_path)
    fake.streams["gh pr checks 7 --watch"] = [1]
    fake.reply("gh pr checks 7 --json name,bucket,link,workflow", (0, "[]"))
    with pytest.raises(_ERROR, match="gh auth status"):
        _HELPER["loop"](fake.host(), _loop_options(attempts=3))
    assert not any(call.startswith("copilot -i ") for call in fake.calls)


def test_loop_respects_the_attempt_bound(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh pr checks 7 --watch"] = [1]
    failing = [
        {"name": "ci", "bucket": "fail", "link": "https://x/actions/runs/42/job/1"}
    ]
    fake.reply(
        "gh pr checks 7 --json name,bucket,link,workflow", (0, json.dumps(failing))
    )
    assert _HELPER["loop"](fake.host(), _loop_options(attempts=2)) is _EXIT.FAILED
    assert fake.index_writes == []
    assert sum(call.startswith("copilot -i ") for call in fake.calls) == 1
    assert fake.calls.count("gh run rerun 42 --failed") == 1
    assert sum(call.startswith("gh pr checks 7 --watch") for call in fake.calls) == 2
    assert len(list((fake.root / "reports").glob("pr-delivery-*/failures.md"))) == 2
    assert fake.calls.index("gh run watch 42 --interval 1") < fake.calls.index(
        "gh run view 42 --log-failed"
    )


@pytest.mark.parametrize("argv", [[], ["-m", _MESSAGE], ["--merge"]])
def test_main_runs_the_delivery_loop_without_a_step(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert _HELPER["main"](argv) == _EXIT.USAGE
    assert "loop needs an interactive terminal" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "deleted"),
    [
        (["loop"], True),
        (["loop", "--keep-branch"], False),
        (["merge"], False),
        (["merge", "--delete-branch"], True),
    ],
)
def test_loop_deletes_the_merged_branch_unless_kept(
    argv: list[str], *, deleted: bool
) -> None:
    arguments = _HELPER["_parser"]().parse_args(argv)
    assert _HELPER["_merge_options"](arguments).delete_branch is deleted


@pytest.mark.parametrize("command", ["merge", "repair"])
def test_main_dispatches_a_step_word_instead_of_the_loop(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert _HELPER["main"]([command]) == _EXIT.USAGE
    assert f"{command} needs an interactive terminal" in capsys.readouterr().err


def test_merge_finishes_locally_when_gh_fails_after_the_merge(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh pr merge 7"] = [1]
    fake.reply("gh pr view 7 --json state --jq .state", (0, "MERGED"))
    merge = _HELPER["MergeOptions"](delete_branch=True)
    assert _HELPER["merge"](fake.host(), merge) is _EXIT.OK
    assert "git switch main" in fake.calls
    fake.reply("gh pr view 7 --json state --jq .state", (0, "OPEN"))
    with pytest.raises(_ERROR, match="gh pr merge failed"):
        _HELPER["merge"](fake.host(), merge)


def test_auto_merge_does_not_request_branch_cleanup(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    merge = _HELPER["MergeOptions"](auto=True, delete_branch=True)
    assert _HELPER["merge"](fake.host(), merge) is _EXIT.OK
    merges = [call for call in fake.calls if call.startswith("gh pr merge")]
    assert merges == [f"gh pr merge 7 --squash --match-head-commit {'a' * 40} --auto"]


@pytest.mark.parametrize("command", ["publish", "repair", "merge", "loop"])
def test_main_refuses_mutating_commands_without_a_terminal(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert _HELPER["main"]([command]) == _EXIT.USAGE
    assert "interactive terminal" in capsys.readouterr().err


def test_loop_stays_pending_until_the_pull_request_shows_the_pushed_head(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git rev-list --count @{upstream}..HEAD", (0, "1"))
    fake.reply(_HEAD_QUERY, (0, "b" * 40))
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.PENDING
    assert "git push --set-upstream origin HEAD" in fake.calls
    assert not any("--watch" in call for call in fake.calls)


def test_loop_offers_the_merge_after_green_checks(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.answers = [False]
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.OK
    assert not any(call.startswith("gh pr merge") for call in fake.calls)
    fake.answers = [True, False]
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.OK
    assert fake.answers == [False]
    assert any(call.startswith("gh pr merge 7 --squash") for call in fake.calls)


def test_loop_keeps_merge_flags_when_it_asks_before_merging(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    merge = _HELPER["MergeOptions"](admin=True, delete_branch=True)
    assert _HELPER["loop"](fake.host(), _loop_options(merge=merge)) is _EXIT.OK
    merges = [call for call in fake.calls if call.startswith("gh pr merge")]
    assert merges == [f"gh pr merge 7 --squash --match-head-commit {'a' * 40} --admin"]
    assert "git branch --delete --force fix/hooks" in fake.calls


def test_loop_does_not_merge_a_head_that_moved_while_checks_ran(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply(_HEAD_QUERY, (0, "a" * 40), (0, "b" * 40))
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.PENDING
    assert not any(call.startswith("gh pr merge") for call in fake.calls)


def test_merge_refuses_a_head_other_than_the_watched_one(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    with pytest.raises(_ERROR, match="moved"):
        _HELPER["merge"](fake.host(), _HELPER["MergeOptions"](), expected_head="b" * 40)
    assert not any(call.startswith("gh pr merge") for call in fake.calls)


@pytest.mark.parametrize("allowed", [frozenset({"fixed.py"}), frozenset()])
def test_repair_commits_refuse_unselected_index_entries(
    tmp_path: Path, allowed: frozenset[str]
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git diff --cached --quiet", (1, ""))
    fake.reply("git diff --cached --name-only -z", (0, "fixed.py\0mine.py\0"))
    step = _publish(message=_MESSAGE, allowed=allowed)
    with pytest.raises(_ERROR, match=r"mine\.py"):
        _HELPER["publish"](fake.host(), step)
    assert fake.index_writes == []
    assert not any(call.startswith("git commit") for call in fake.calls)


def _new_pull_request(tmp_path: Path) -> _Fake:
    fake = _fake(tmp_path)
    fake.reply(_PR_LIST, (0, "[]"), (0, json.dumps([_PR_ROW])))
    fake.reply("git var GIT_EDITOR", (0, "editor --wait"))
    template = tmp_path / ".github" / "pull_request_template.md"
    template.parent.mkdir()
    template.write_text("## Summary\n\n<!-- what and why -->\n", encoding="utf-8")
    return fake


def test_publish_refuses_an_unfilled_pull_request_template(tmp_path: Path) -> None:
    fake = _new_pull_request(tmp_path)
    with pytest.raises(_ERROR, match="unfilled template"):
        _HELPER["publish"](fake.host(), _publish(title="fix: x"))
    assert any(call.startswith("editor --wait ") for call in fake.calls)
    assert not any(call.startswith("gh pr create") for call in fake.calls)


def test_publish_opens_the_pull_request_with_the_filled_template(
    tmp_path: Path,
) -> None:
    fake = _new_pull_request(tmp_path)
    fake.edit = "## Summary\n\nFixes the hook failures.\n"
    _HELPER["publish"](fake.host(), _publish(title="fix: x"))
    create = next(call for call in fake.calls if call.startswith("gh pr create"))
    body = Path(create.split("--body-file ", 1)[1])
    assert body.read_text(encoding="utf-8") == fake.edit
    assert body.parent.parent == tmp_path / "reports"


def test_status_prints_a_read_only_preflight(tmp_path: Path) -> None:
    fake = _fake(tmp_path, branch="main")
    fake.reply(_PR_LIST, (0, "[]"))
    lines: list[str] = []
    host = _HELPER["Host"](
        capture=fake.capture,
        stream=fake.stream,
        ask=fake.ask,
        prompt=fake.prompt,
        say=lines.append,
        which=lambda _name: None,
    )
    assert _HELPER["status"](host) is _EXIT.OK
    text = "\n".join(lines)
    assert "branch: main -> main" in text
    assert "moves local changes to a new topic branch" in text
    assert "--agent manual" in text
    writes = ("git add", "git commit", "git push", "gh pr create", "gh pr merge")
    assert not any(call.startswith(writes) for call in fake.calls)


def test_loop_keeps_the_body_draft_and_title_after_a_hook_rejection(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply(_PR_LIST, (0, "[]"), (0, json.dumps([_PR_ROW])))
    fake.reply("git diff --cached --quiet", (1, ""))
    fake.reply("git diff --cached --name-only -z", (0, "a.py\0"))
    fake.reply("git commit --message fix: x", (1, "hook"), (1, "hook"), (0, ""))
    status = "git status --porcelain=v1 -z --untracked-files=all"
    fake.reply(status, (0, "M  a.py\0"))
    _cached_index(fake, "a.py", blob="b")
    _repair_edits(fake, "a.py")
    body = tmp_path / "body.md"
    body.write_text("## Summary\n\nWhy.\n", encoding="utf-8")
    first = _publish(
        message=_MESSAGE,
        draft=True,
        body_file=body,
        title="fix(api): y",
    )
    options = _loop_options(attempts=2, publish=first)
    assert _HELPER["loop"](fake.host(), options) is _EXIT.OK
    assert fake.index_writes == [_COMMIT, _COMMIT]
    assert sum(_MESSAGE in question for question in fake.questions) == 2
    assert sum(call.startswith("copilot -i ") for call in fake.calls) == 1
    create = next(call for call in fake.calls if call.startswith("gh pr create"))
    assert "--title fix(api): y" in create
    assert create.endswith(f"--body-file {body} --draft")


def test_loop_commits_repairs_with_the_fix_message_on_an_existing_pull_request(
    tmp_path: Path,
) -> None:
    fake = _failed_checks(tmp_path)
    fake.reply("git diff --cached --quiet", (0, ""), (0, ""), (1, ""))
    fake.reply("git diff --cached --name-only -z", (0, "a.py\0"))
    status = "git status --porcelain=v1 -z --untracked-files=all"
    fake.reply(status, (0, ""))
    _repair_edits(fake, "a.py")
    assert _HELPER["loop"](fake.host(), _loop_options(attempts=2)) is _EXIT.OK
    assert fake.index_writes == [
        ("commit", "--message", "fix: address failing pull request checks")
    ]
    assert f"git commit --message {_HELPER['_FIX_MESSAGE']}" in fake.calls


def test_merge_honours_required_only_checks(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply("gh pr checks 7", (8, ""))
    fake.reply("gh pr checks 7 --required", (0, ""))
    options = _HELPER["MergeOptions"](required=True)
    assert _HELPER["merge"](fake.host(), options) is _EXIT.OK
    assert "gh pr checks 7" not in fake.calls


def test_changed_since_skips_untracked_files_the_repair_deleted(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    scratch = tmp_path / "scratch.txt"
    scratch.write_text("tmp", encoding="utf-8")
    status = "git status --porcelain=v1 -z --untracked-files=all"
    fake.reply(status, (0, "?? scratch.txt\0"))
    before = _HELPER["fingerprint"](fake.host())
    scratch.unlink()
    fake.reply(status, (0, ""))
    assert _HELPER["changed_since"](fake.host(), before) == []


_STATUS = "git status --porcelain=v1 -z --untracked-files=all"
_MERGED_LIST = _PR_LIST.replace("--state open", "--state merged")
_ON_BASE = f"git merge-base --is-ancestor {'a' * 40} origin/main"
_WRITES = (
    "git switch",
    "git pull",
    "git branch --delete",
    "git push",
    "gh pr create",
    "gh pr merge",
)


def test_loop_moves_staged_work_on_the_base_branch_to_a_topic_branch(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path, branch="main")
    fake.reply("git rev-list --count origin/main..HEAD", (0, "0"))
    fake.reply(_STATUS, (0, "M  a.py\0"))
    _cached_index(fake, "a.py", blob="b")
    topic = "fix/handle-empty-input"
    fake.reply(("branch", "--show-current"), (0, "main"), (0, topic))
    fake.reply(_PR_LIST.replace("fix/hooks", topic), (0, json.dumps([_PR_ROW])))
    message = "fix(api): Handle empty input!"
    options = _loop_options(publish=_publish(message=message))
    assert _HELPER["loop"](fake.host(), options) is _EXIT.OK
    assert fake.index_writes == [("commit", "--message", message)]
    assert "git switch --create fix/handle-empty-input" in fake.calls


def test_loop_on_a_clean_base_branch_has_nothing_to_deliver(tmp_path: Path) -> None:
    fake = _fake(tmp_path, branch="main")
    fake.reply("git rev-list --count origin/main..HEAD", (0, "0"))
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.OK
    assert not any(call.startswith(_WRITES) for call in fake.calls)
    assert fake.index_writes == []


def test_loop_refuses_commits_on_the_base_branch_that_origin_lacks(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path, branch="main")
    fake.reply("git rev-list --count origin/main..HEAD", (0, "2"))
    fake.reply(_STATUS, (0, " M a.py\0"))
    with pytest.raises(_ERROR, match="origin/main lacks"):
        _HELPER["loop"](fake.host(), _loop_options(publish=_publish(message="fix: x")))
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_loop_rerun_after_the_merge_only_finishes_locally(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply(
        "git ls-remote origin refs/heads/fix/hooks",
        (0, f"{'a' * 40}\trefs/heads/fix/hooks"),
    )
    merge = _HELPER["MergeOptions"](delete_branch=True)
    assert _HELPER["loop"](fake.host(), _loop_options(merge=merge)) is _EXIT.OK
    finish = [call for call in fake.calls if call.startswith(_WRITES)]
    assert finish == [
        "git switch main",
        "git pull --ff-only origin main",
        "git branch --delete --force fix/hooks",
        "git push origin --delete fix/hooks",
    ]


def test_loop_rerun_after_the_merge_keeps_a_kept_or_dirty_branch(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    assert _HELPER["loop"](fake.host(), _loop_options()) is _EXIT.OK
    fake.reply(_STATUS, (0, " M a.py\0"))
    merge = _HELPER["MergeOptions"](delete_branch=True)
    assert _HELPER["loop"](fake.host(), _loop_options(merge=merge)) is _EXIT.FAILED
    assert not any(call.startswith(_WRITES) for call in fake.calls)


def test_loop_refuses_to_republish_commits_a_merged_pull_request_contains(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git rev-parse HEAD", (0, "c" * 40))
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply(_ON_BASE, (1, ""))
    fake.reply(_PR_LIST, (0, "[]"))
    with pytest.raises(_ERROR, match="already merged fix/hooks"):
        _HELPER["loop"](fake.host(), _loop_options())
    assert not any(call.startswith(_WRITES) for call in fake.calls)


@pytest.mark.parametrize(
    ("on_base", "open_list"), [(0, "[]"), (1, json.dumps([_PR_ROW]))]
)
def test_merged_history_is_not_republished_only_when_nothing_carries_it(
    tmp_path: Path, on_base: int, open_list: str
) -> None:
    """A merge-commit head on the base or an open PR is not a republish."""
    fake = _fake(tmp_path)
    fake.reply("git rev-parse HEAD", (0, "c" * 40))
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply(_ON_BASE, (on_base, ""))
    fake.reply(_PR_LIST, (0, open_list))
    host = fake.host()
    assert _HELPER["merged_pull_request"](host, "fix/hooks", "main") is None


def test_rerun_finishes_a_merge_that_carried_the_local_head_forward(
    tmp_path: Path,
) -> None:
    """A web-UI "Update branch" leaves the local head behind the merged one."""
    fake = _fake(tmp_path)
    fake.reply("git rev-parse HEAD", (0, "c" * 40))
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply("git merge-base --is-ancestor HEAD origin/main", (1, ""))
    merged = _HELPER["merged_pull_request"](fake.host(), "fix/hooks", "main")
    assert merged is not None
    assert merged.number == 7


def test_rerun_does_not_claim_a_merge_the_local_head_is_not_part_of(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git rev-parse HEAD", (0, "c" * 40))
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply(f"git merge-base --is-ancestor HEAD {'a' * 40}", (1, ""))
    fake.reply("git merge-base --is-ancestor HEAD origin/main", (1, ""))
    fake.reply(_PR_LIST, (0, json.dumps([_PR_ROW])))
    assert _HELPER["merged_pull_request"](fake.host(), "fix/hooks", "main") is None


@pytest.mark.parametrize("fetch", [True, False])
def test_merged_head_known_only_to_github_is_fetched_except_for_status(
    tmp_path: Path, fetch: bool
) -> None:
    fake = _fake(tmp_path)
    fake.reply("git rev-parse HEAD", (0, "c" * 40))
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply(f"git cat-file -e {'a' * 40}^{{commit}}", (1, ""))
    fake.reply("git merge-base --is-ancestor HEAD origin/main", (1, ""))
    host = fake.host()
    _HELPER["merged_pull_request"](host, "fix/hooks", "main", fetch=fetch)
    fetched = f"git fetch --quiet origin {'a' * 40}" in fake.calls
    assert fetched is fetch


def test_rerun_after_the_merge_keeps_another_remote_head_and_stops_on_divergence(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply(_MERGED_LIST, (0, json.dumps([_PR_ROW])))
    fake.reply(
        "git ls-remote origin refs/heads/fix/hooks",
        (0, f"{'b' * 40}\trefs/heads/fix/hooks"),
    )
    merge = _HELPER["MergeOptions"](delete_branch=True)
    assert _HELPER["loop"](fake.host(), _loop_options(merge=merge)) is _EXIT.OK
    assert "git push origin --delete fix/hooks" not in fake.calls
    fake.streams["git pull --ff-only"] = [1]
    with pytest.raises(_ERROR, match="cannot fast-forward"):
        _HELPER["loop"](fake.host(), _loop_options(merge=merge))


def test_status_treats_a_pull_request_without_checks_as_pending(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh pr checks 7"] = [1]
    fake.reply("gh pr checks 7 --json name", (1, "no checks reported on the branch"))
    assert _HELPER["status"](fake.host()) is _EXIT.PENDING


@pytest.mark.parametrize("flag", ["--interval", "--timeout"])
def test_check_options_reject_values_below_one(flag: str) -> None:
    arguments = _HELPER["_parser"]().parse_args(["checks", flag, "0"])
    with pytest.raises(_ERROR, match="at least 1"):
        _HELPER["_check_options"](arguments)


def test_repair_step_refuses_a_pull_request_without_failed_checks(
    tmp_path: Path,
) -> None:
    fake = _fake(tmp_path)
    fake.reply("gh pr checks 7 --json name,bucket,link,workflow", (0, "[]"))
    arguments = _HELPER["_parser"]().parse_args(["repair"])
    with pytest.raises(_ERROR, match="no failed checks on #7"):
        _HELPER["run"](fake.host(), arguments)
    assert not any(call.startswith("copilot") for call in fake.calls)


@pytest.mark.parametrize(
    "argv",
    [
        ["publish", "--title", "Fix things"],
        ["loop", "-m", "fixed it"],
        ["loop", "--fix-message", "fixed it"],
    ],
)
def test_non_conventional_text_is_rejected_before_any_command(
    tmp_path: Path, argv: list[str]
) -> None:
    fake = _fake(tmp_path)
    arguments = _HELPER["_parser"]().parse_args(argv)
    with pytest.raises(_ERROR, match="Conventional Commit subject"):
        _HELPER["run"](fake.host(), arguments)
    assert fake.calls == []


def test_pull_request_row_without_an_integer_number_is_refused() -> None:
    with pytest.raises(_ERROR, match="without a number"):
        _HELPER["_pull_request"]({**_PR_ROW, "number": "7"})


def test_rerun_attempts_every_run_and_reports_any_start(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.streams["gh run rerun 42"] = [1]
    failures = [
        {"name": "a", "bucket": "fail", "link": "https://x/actions/runs/41/job/1"},
        {"name": "b", "bucket": "fail", "link": "https://x/actions/runs/42/job/2"},
    ]
    assert _HELPER["_rerun"](fake.host(), failures) is True
    assert "gh run rerun 41 --failed" in fake.calls
    assert "gh run rerun 42 --failed" in fake.calls


def test_failed_fetch_of_a_remote_head_raises(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply(f"git cat-file -e {'b' * 40}^{{commit}}", (1, ""))
    fake.reply(f"git fetch --quiet origin {'b' * 40}", (1, ""))
    with pytest.raises(_ERROR):
        _HELPER["_fetch_commit"](fake.host(), "b" * 40)


def test_unreadable_pull_request_list_raises_a_delivery_error(tmp_path: Path) -> None:
    fake = _fake(tmp_path)
    fake.reply(_PR_LIST, (0, "not json"))
    with pytest.raises(_ERROR, match="unreadable output"):
        _HELPER["_current_pull_request"](fake.host())
