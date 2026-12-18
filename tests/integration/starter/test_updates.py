"""Synthetic version-to-version Copier qualification, not published-history certification.

Only current template inputs are copied. Two immutable local tags differ in
one README heading and the Copilot question defaults and checker.
Legacy answers omit ``framework`` and ``web`` explicitly.
No generated tasks, dependency resolution, remote Git, or application runtime runs.
"""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import functools
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from tests.integration.starter.rendering import build_once, copy_template, shared_root
import yaml

# Git-backed renders query file modes per file on Windows; match the starter
# process budget while retaining pytest's existing per-test timeout.
_TIMEOUT_SECONDS = 180
_V1 = "v1.0.0"
_V2 = "v2.0.0"
_ANSWERS = ".copier-answers.yml"
_SETTINGS = ".vscode/settings.json"
_CHECKER = "scripts/check_chat_settings.py"
_CHECKER_COMMAND = (
    b"      - uv run --locked --no-sync python scripts/check_chat_settings.py\n"
)
_CHAT_DEFAULTS = (
    b'  "chat.defaultConfiguration": {\n    "mode": "interactive"\n  },\n'
    b'  "chat.autoReply": false,\n'
)
_TITLE_V1 = b"# update-app\n"
_TITLE_V2 = b"# update-app (synthetic v2)\n"
_KIT_COMMIT = "a" * 40  # Render-only coordinate; never resolved.
_LOCKS = {
    "uv.lock": b"# Synthetic consumer uv lock; not a resolved dependency graph.\n",
    "apm.lock.yaml": b"# Synthetic consumer APM lock; no installed capabilities.\n",
}
_BUN_LOCK = b'{"lockfileVersion": 1, "workspaces": {}, "packages": {}}\n'
# Copier skips two provable no-ops that cost seconds each on Windows: the
# per-file Git index sync for non-executable sources, which these consumers
# already index as non-executable, and the shell-script ``submodule update``
# after each of its template clones when the checkout has no ``.gitmodules``.
# Executable sources and real submodules still run. Patching by name fails
# loudly if Copier renames either hook.
_COPIER_BOOTSTRAP = """
import runpy, sys
from copier import _vcs
from copier._main import Worker
from plumbum import local
sync = Worker._sync_git_index_executable_bit
def selective(self, path, mode):
    if mode & 0o111:
        sync(self, path, mode)
Worker._sync_git_index_executable_bit = selective
class Git:
    def __init__(self, git):
        self.git = git
    def __call__(self, *arguments, **options):
        if arguments[:2] == ("submodule", "update") and not (
            local.cwd / ".gitmodules"
        ).exists():
            return ""
        return self.git(*arguments, **options)
    def __getitem__(self, arguments):
        return self.git[arguments]
    def __getattr__(self, name):
        return getattr(self.git, name)
get_git = _vcs.get_git
_vcs.get_git = lambda *arguments, **options: Git(get_git(*arguments, **options))
sys.argv = ["copier", *sys.argv[1:]]
runpy.run_module("copier", run_name="__main__", alter_sys=True)
"""

pytestmark = pytest.mark.slow
# Each update case renders, locks and updates two projects; under on-access
# scanning that exceeds the suite-wide 300 s per-test limit.
_UPDATE_TIMEOUT_SECONDS = 900


def _environment(home: Path) -> dict[str, str]:
    """Return isolated Git and Copier settings for local-only child processes."""
    home.mkdir()
    empty = home / "empty"
    empty.write_text("", encoding="utf-8")
    settings = home / "copier.yml"
    settings.write_text("{}\n", encoding="utf-8")
    hooks = home / "hooks"
    hooks.mkdir()
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("GIT_", "COPIER_", "PYTHON"))
    }
    environment.update(
        HOME=str(home),
        USERPROFILE=str(home),
        XDG_CONFIG_HOME=str(home),
        COPIER_SETTINGS_PATH=str(settings),
        PYTHONNOUSERSITE="1",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=str(empty),
        GIT_TEMPLATE_DIR=str(hooks),
        GIT_ALLOW_PROTOCOL="file",
        GIT_TERMINAL_PROMPT="0",
        GIT_AUTHOR_NAME="Synthetic Consumer",
        GIT_AUTHOR_EMAIL="consumer@example.invalid",
        GIT_COMMITTER_NAME="Synthetic Consumer",
        GIT_COMMITTER_EMAIL="consumer@example.invalid",
        GIT_AUTHOR_DATE="2000-01-01T00:00:00Z",
        GIT_COMMITTER_DATE="2000-01-01T00:00:00Z",
    )
    config = {
        "core.hooksPath": str(hooks),
        "core.autocrlf": "false",
        "core.longpaths": "true",
        "core.attributesFile": str(empty),
        "core.excludesFile": str(empty),
        "commit.gpgSign": "false",
        "tag.gpgSign": "false",
        "init.defaultBranch": "main",
    }
    environment["GIT_CONFIG_COUNT"] = str(len(config))
    for index, (key, value) in enumerate(config.items()):
        environment[f"GIT_CONFIG_KEY_{index}"] = key
        environment[f"GIT_CONFIG_VALUE_{index}"] = value
    return environment


@dataclass(frozen=True, slots=True, kw_only=True)
class LocalCopier:
    """Run installed tools only in disposable local repositories."""

    source: Path
    environment: dict[str, str]
    git_executable: str

    def run(
        self, cwd: Path, *command: str, success: bool = True
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(  # noqa: S603 - fixed tools, local synthetic arguments
            command,
            cwd=cwd,
            env=self.environment,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_TIMEOUT_SECONDS,
            check=False,
        )
        assert (result.returncode == 0) is success, (
            f"Expected {'success' if success else 'rejection'}: {command}\n"
            f"exit={result.returncode}\n{result.stdout}\n{result.stderr}"
        )
        return result

    def git(self, cwd: Path, *arguments: str) -> str:
        return self.run(cwd, self.git_executable, "--no-pager", *arguments).stdout

    def commit(self, cwd: Path) -> None:
        self.git(cwd, "add", "--all")
        self.git(cwd, "commit", "--quiet", "-m", "Synthetic qualification state")

    def copier(
        self, cwd: Path, action: str, *arguments: str, success: bool = True
    ) -> subprocess.CompletedProcess[str]:
        return self.run(
            cwd,
            sys.executable,
            "-c",
            _COPIER_BOOTSTRAP,
            action,
            "--defaults",
            "--skip-tasks",
            *arguments,
            success=success,
        )

    def consumer(self, seed: Path, destination: Path) -> Path:
        shutil.copytree(seed, destination)
        self.git(destination, "init", "--quiet")
        self.commit(destination)
        return destination

    def update(
        self, destination: Path, *arguments: str, success: bool = True
    ) -> subprocess.CompletedProcess[str]:
        return self.copier(
            destination,
            "update",
            "--vcs-ref",
            _V2,
            *arguments,
            ".",
            success=success,
        )


@pytest.fixture(scope="module")
def local_copier(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LocalCopier]:
    git = shutil.which("git")
    if git is None:
        pytest.skip("Synthetic Copier update qualification requires local Git")
    environment = _environment(tmp_path_factory.mktemp("up") / "home")
    source = shared_root(tmp_path_factory) / "up" / "template"
    runner = LocalCopier(source=source, environment=environment, git_executable=git)

    def tag_versions(source: Path) -> None:
        copy_template(source)
        config = yaml.safe_load((source / "copier.yml").read_bytes())
        for feature in ("_tasks", "_migrations", "_jinja_extensions"):
            assert not config.get(feature), f"{feature} needs a separate safety review"
        template_root = source / "packages/starter/template"
        settings = template_root / f"{_SETTINGS}.jinja"
        taskfile = template_root / "Taskfile.yml.jinja"
        current, current_tasks = settings.read_bytes(), taskfile.read_bytes()
        assert _CHAT_DEFAULTS in current
        settings.write_bytes(current.replace(_CHAT_DEFAULTS, b"", 1))
        checker = next(
            (template_root / "scripts").glob("*check_chat_settings.py*.jinja")
        )
        checker_include = checker.read_bytes()
        checker.unlink()
        assert _CHECKER_COMMAND in current_tasks
        taskfile.write_bytes(current_tasks.replace(_CHECKER_COMMAND, b"", 1))
        runner.git(source, "init", "--quiet")
        runner.commit(source)
        runner.git(source, "tag", _V1)
        readme = source / "packages/starter/template/README.md.jinja"
        settings.write_bytes(current)
        checker.write_bytes(checker_include)
        taskfile.write_bytes(current_tasks)
        original = readme.read_bytes()
        title = b"# {{ project_name }}\n"
        assert original.startswith(title), (
            "Synthetic version delta needs the README title"
        )
        readme.write_bytes(
            original.replace(title, b"# {{ project_name }} (synthetic v2)\n", 1)
        )
        runner.commit(source)
        runner.git(source, "tag", _V2)

    # Every xdist worker shares one tagged template for the session.
    build_once(source, tag_versions)
    commits = tuple(runner.git(source, "rev-parse", tag) for tag in (_V1, _V2))
    assert commits[0] != commits[1], "Qualification requires two distinct commits"
    yield runner
    assert commits == tuple(runner.git(source, "rev-parse", tag) for tag in (_V1, _V2))
    assert not runner.git(source, "status", "--porcelain"), "Template was mutated"


@pytest.fixture(scope="module")
def seeds(
    local_copier: LocalCopier, tmp_path_factory: pytest.TempPathFactory
) -> dict[str, Path]:
    cases = ("django-react", "legacy-fastapi")

    def render_seed(root: Path, case: str) -> None:
        destination = root / case
        selection = (
            ("--data", "framework=django", "--data", "web=react")
            if case == "django-react"
            else ()
        )
        local_copier.copier(
            root,
            "copy",
            "--vcs-ref",
            _V1,
            "--data",
            "project_name=update-app",
            "--data",
            "kind=fullstack",
            "--data",
            "service=api",
            "--data",
            f"kit_commit={_KIT_COMMIT}",
            *selection,
            str(local_copier.source),
            str(destination),
        )
        if case == "legacy-fastapi":
            # Model persisted pre-question answers, not a real historic release.
            answers = _answers(destination)
            del answers["framework"]
            del answers["web"]
            (destination / _ANSWERS).write_text(
                yaml.safe_dump(answers), encoding="utf-8"
            )

    def render_seeds(root: Path) -> None:
        root.mkdir()
        # Each case renders in its own Copier process into its own folder.
        with ThreadPoolExecutor(max_workers=len(cases)) as pool:
            list(pool.map(functools.partial(render_seed, root), cases))

    # Tests copy seeds before changing them, so every worker shares one render.
    root = build_once(local_copier.source.with_name("seeds"), render_seeds)
    return {case: root / case for case in cases}


def _answers(root: Path) -> dict[str, object]:
    return yaml.safe_load((root / _ANSWERS).read_bytes())


def _files(root: Path) -> dict[str, bytes]:
    """Return every consumer file byte-for-byte, without traversing Git metadata."""
    result = {}
    for directory, children, files in root.walk():
        if ".git" in children:
            children.remove(".git")
        for name in files:
            path = directory / name
            result[path.relative_to(root).as_posix()] = path.read_bytes()
    return result


def _assert_files(root: Path, expected: dict[str, bytes]) -> None:
    actual = _files(root)
    changed = sorted(
        name
        for name in actual.keys() | expected.keys()
        if actual.get(name) != expected.get(name)
    )
    assert not changed, (
        f"Unexpected added, removed or changed consumer files: {changed}"
    )


def _edit_consumer(root: Path) -> dict[str, bytes]:
    files = {
        **_LOCKS,
        "consumer-notes.txt": b"Consumer-owned notes survive template updates.\n",
        ".env": b"APP_ENVIRONMENT=local\n",
    }
    if (root / "web").exists():
        files["web/bun.lock"] = _BUN_LOCK
        files["web/src/consumer.ts"] = b"export const consumer = true;\n"
    for name, content in files.items():
        (root / name).write_bytes(content)
    readme = root / "README.md"
    readme.write_bytes(readme.read_bytes() + b"\nConsumer-owned README addition.\n")
    return files


@pytest.mark.parametrize("case", ["django-react", "legacy-fastapi"])
def test_saved_answers_replay_the_same_generated_files(
    local_copier: LocalCopier, seeds: dict[str, Path], tmp_path: Path, case: str
) -> None:
    seed = seeds[case]
    saved = _answers(seed)
    assert saved["_commit"] == _V1
    assert Path(str(saved["_src_path"])) == local_copier.source
    if case == "legacy-fastapi":
        assert not {"framework", "web"} & saved.keys()
    replay = tmp_path / "replay"
    local_copier.copier(
        tmp_path,
        "copy",
        "--vcs-ref",
        str(saved["_commit"]),
        "--data-file",
        str(seed / _ANSWERS),
        str(saved["_src_path"]),
        str(replay),
    )
    expected = _files(seed)
    if case == "legacy-fastapi":
        # Only newly persisted default answers may differ; application bytes may not.
        assert _answers(replay) == {**saved, "framework": "fastapi", "web": "none"}
        expected[_ANSWERS] = (replay / _ANSWERS).read_bytes()
    _assert_files(replay, expected)


@pytest.mark.timeout(_UPDATE_TIMEOUT_SECONDS)
@pytest.mark.parametrize("case", ["django-react", "legacy-fastapi"])
def test_update_preserves_consumer_changes_and_locks_then_is_a_noop(
    local_copier: LocalCopier, seeds: dict[str, Path], tmp_path: Path, case: str
) -> None:
    root = local_copier.consumer(seeds[case], tmp_path / "consumer")
    _edit_consumer(root)
    settings = root / _SETTINGS
    content = settings.read_bytes()
    settings.write_bytes(content.replace(b"{\n", b'{\n  "window.zoomLevel": 1,\n', 1))
    local_copier.commit(root)
    expected = _files(root)
    saved = _answers(root)
    assert expected["README.md"].startswith(_TITLE_V1)
    previous_settings = json.loads(expected[_SETTINGS])
    assert previous_settings["window.zoomLevel"] == 1
    assert "chat.defaultConfiguration" not in previous_settings

    local_copier.update(root)

    assert _answers(root) == {
        **saved,
        "_commit": _V2,
        "framework": "django" if case == "django-react" else "fastapi",
        "web": "react" if case == "django-react" else "none",
    }, "Update must advance provenance and retain/replay the selected answers"
    assert json.loads(settings.read_bytes()) == {
        **previous_settings,
        "chat.defaultConfiguration": {"mode": "interactive"},
        "chat.autoReply": False,
    }
    expected[_SETTINGS] = settings.read_bytes()
    expected[_CHECKER] = (root / _CHECKER).read_bytes()
    expected["Taskfile.yml"] = expected["Taskfile.yml"].replace(
        b"      - uv lock --check\n", b"      - uv lock --check\n" + _CHECKER_COMMAND, 1
    )
    expected["README.md"] = expected["README.md"].replace(_TITLE_V1, _TITLE_V2, 1)
    expected[_ANSWERS] = (root / _ANSWERS).read_bytes()
    _assert_files(root, expected)
    local_copier.commit(root)
    head = local_copier.git(root, "rev-parse", "HEAD")

    local_copier.update(root)

    _assert_files(root, expected)
    assert not local_copier.git(root, "status", "--porcelain"), "No-op dirtied Git"
    assert local_copier.git(root, "rev-parse", "HEAD") == head, "No-op created a commit"


def test_existing_library_receives_and_runs_chat_checker(
    local_copier: LocalCopier, tmp_path: Path
) -> None:
    seed = tmp_path / "seed"
    local_copier.copier(
        tmp_path,
        "copy",
        "--vcs-ref",
        _V1,
        "--data",
        "kind=library",
        str(local_copier.source),
        str(seed),
    )
    settings = seed / _SETTINGS
    settings.write_bytes(
        settings.read_bytes().replace(
            b"{\n", b'{\n  "chat.tools.terminal.autoApprove": {"echo": false},\n', 1
        )
    )
    root = local_copier.consumer(seed, tmp_path / "consumer")
    assert not (root / _CHECKER).exists()
    before = json.loads((root / _SETTINGS).read_bytes())

    local_copier.update(root)

    assert _CHECKER_COMMAND in (root / "Taskfile.yml").read_bytes()
    assert json.loads((root / _SETTINGS).read_bytes()) == {
        **before,
        "chat.defaultConfiguration": {"mode": "interactive"},
        "chat.autoReply": False,
    }
    local_copier.run(root, sys.executable, "-I", _CHECKER)


def test_deselection_removes_generated_web_files_but_keeps_consumer_files(
    local_copier: LocalCopier, seeds: dict[str, Path], tmp_path: Path
) -> None:
    root = local_copier.consumer(seeds["django-react"], tmp_path / "consumer")
    web_files = {name for name in _files(root) if name.startswith("web/")}
    assert "web/package.json" in web_files, "The baseline must really select React"
    owned = _edit_consumer(root)
    local_copier.commit(root)

    local_copier.update(root, "--data", "web=none")

    assert _answers(root)["web"] == "none"
    assert _answers(root)["_commit"] == _V2
    remaining = _files(root)
    assert not web_files & remaining.keys(), "Deselected template web files survived"
    for name, content in owned.items():
        assert remaining.get(name) == content, (
            f"Deselection damaged consumer file {name}"
        )
    assert (root / "src/app/wsgi.py").is_file(), "Django API must remain selected"
    tasks = yaml.safe_load((root / "Taskfile.yml").read_bytes())["tasks"]
    assert not any(name.startswith("web:") for name in tasks), "Web tasks survived"
    assert b"## Single-page app" not in remaining["README.md"]


def test_overlapping_update_leaves_explicit_conflict_evidence(
    local_copier: LocalCopier, seeds: dict[str, Path], tmp_path: Path
) -> None:
    root = local_copier.consumer(seeds["django-react"], tmp_path / "consumer")
    owned = _edit_consumer(root)
    readme = root / "README.md"
    consumer_title = b"# Consumer-owned title\n"
    readme.write_bytes(readme.read_bytes().replace(_TITLE_V1, consumer_title, 1))
    local_copier.commit(root)

    local_copier.update(root, "--conflict", "inline")

    content = readme.read_bytes()
    for marker in (b"<<<<<<< ", b"=======\n", b">>>>>>> "):
        assert marker in content, f"Missing explicit conflict marker {marker!r}"
    assert consumer_title in content, "Conflict silently lost the consumer's edit"
    assert _TITLE_V2 in content, "Conflict must expose the incoming template edit"
    assert b"Consumer-owned README addition." in content
    for name, expected in owned.items():
        assert (root / name).read_bytes() == expected, f"Conflict damaged {name}"


def test_invalid_update_answer_is_rejected_without_changing_consumer(
    local_copier: LocalCopier, seeds: dict[str, Path], tmp_path: Path
) -> None:
    root = local_copier.consumer(seeds["django-react"], tmp_path / "consumer")
    before = _files(root)

    result = local_copier.update(root, "--data", "cache=redis", success=False)

    assert "The Redis rate limiter is part of the FastAPI runtime" in (
        result.stdout + result.stderr
    ), "The update must explain why Django cannot select the FastAPI Redis adapter"
    _assert_files(root, before)
    assert not local_copier.git(root, "status", "--porcelain"), (
        "Rejected update dirtied Git"
    )
