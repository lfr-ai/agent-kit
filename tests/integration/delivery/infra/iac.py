"""Shared offline harness for the delivery IaC composition tests.

Each test module binds its own timeout in a local ``_run`` and passes it here.
A timed-out tool is stopped with its whole process tree, because Terraform
starts provider plugins as child processes that would otherwise keep running.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import contextlib
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from typing import TYPE_CHECKING, Final

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

type Run = Callable[..., subprocess.CompletedProcess[str]]
type Network = tuple[str, str]
type Case = tuple[str, str | None]
type VariableCase = tuple[Mapping[str, object], str | None]

MIRROR_SKIP_REASON: Final[str] = (
    "Full AzAPI validation needs reviewed Azure/azapi 2.13.0 in "
    "CONTAINER_APPS_AZAPI_MIRROR; no provider install attempted."
)
CACHED_MIRROR_SKIP_REASON: Final[str] = (
    "Full AzAPI validation needs cached Azure/azapi 2.13.0 in "
    "CONTAINER_APPS_AZAPI_MIRROR; no provider download attempted."
)
RESOURCE_TYPES: Final[re.Pattern[str]] = re.compile(
    r"""(?:resource \w+ '|type\s*=\s*")([\w./]+@[\w-]+)"""
)
_TASKKILL = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32/taskkill.exe"
_STOP_TIMEOUT_SECONDS = 60
_GROUP_POLL_SECONDS = 0.05
_FAILED_CASE = re.compile(r"^case(\d+)\.tftest\.hcl\.\.\. fail$", re.MULTILINE)
# Rejected Bicep cases each run their own snapshot; a few run at once.
SNAPSHOT_WORKERS: Final[int] = 4
# A snapshot reports a fail() guard as an invalid template variable.
_GUARD_FAILURE = "The template variable '"
# The pinned compiler: older ones lack BCP452-free snapshots and newer types.
BICEP_FLOOR: Final[tuple[int, int, int]] = (0, 49, 2)
_BICEP_VERSION = re.compile(r"version (\d+)\.(\d+)\.(\d+)")


def _version(text: str) -> tuple[int, ...] | None:
    found = _BICEP_VERSION.search(text)
    return tuple(int(part) for part in found.groups()) if found else None


@functools.cache
def _bicep_version(path: str) -> str:
    """Return the installed compiler's ``bicep --version`` output, run once."""
    return subprocess.run(  # noqa: S603 - the resolved installed compiler
        [path, "--version"],
        capture_output=True,
        text=True,
        timeout=_STOP_TIMEOUT_SECONDS,
        check=False,
    ).stdout.strip()


def executable(name: str) -> str:
    """Return an installed tool; skip when missing, fail below the Bicep floor.

    Args:
        name (str): Tool name; ``bicep`` falls back to the Azure CLI's copy.

    Returns:
        str: The executable path.
    """
    fallback = Path.home() / ".azure/bin/bicep.exe"
    found = shutil.which(name) or (
        str(fallback) if name == "bicep" and fallback.is_file() else None
    )
    if found is None:
        pytest.skip(f"{name} is not installed; nothing is downloaded or installed")
    if name == "bicep":
        reported = _bicep_version(found)
        version = _version(reported)
        if version is None or version < BICEP_FLOOR:
            # Older compilers lack the snapshot outputs and type index these use;
            # failing keeps an outdated workstation from passing verification.
            pytest.fail(
                f"requires pinned Bicep >= {'.'.join(map(str, BICEP_FLOOR))}; "
                f"found {reported or 'no version'} at {found}"
            )
    return found


def _stop_tree(process: subprocess.Popen[str]) -> None:
    """Stop a timed-out tool together with every process it started."""
    if sys.platform == "win32":
        # A hung taskkill must not skip the direct kill below.
        with contextlib.suppress(subprocess.TimeoutExpired):
            subprocess.run(  # noqa: S603 - fixed system executable, integer PID only
                [str(_TASKKILL), "/T", "/F", "/PID", str(process.pid)],
                capture_output=True,
                timeout=_STOP_TIMEOUT_SECONDS,
                check=False,
            )
    else:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, signal.SIGKILL)
    process.kill()


def _complete(
    command: list[str], workdir: Path, environment: Mapping[str, str], timeout: int
) -> subprocess.CompletedProcess[str]:
    with subprocess.Popen(  # noqa: S603 - installed tools on synthetic offline inputs
        command,
        cwd=workdir,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        # A new POSIX session lets killpg reach provider plugins as well.
        start_new_session=sys.platform != "win32",
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _stop_tree(process)
            process.communicate(timeout=_STOP_TIMEOUT_SECONDS)
            _await_group_exit(process.pid)
            raise
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def _await_group_exit(group: int) -> None:
    """Wait for SIGKILLed group members, whose exit is asynchronous, to be gone."""
    if sys.platform == "win32":
        return
    deadline = time.monotonic() + _STOP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            os.killpg(group, 0)
        except ProcessLookupError:
            return
        time.sleep(_GROUP_POLL_SECONDS)


def run(
    name: str, workdir: Path, *arguments: str, timeout: int
) -> subprocess.CompletedProcess[str]:
    """Run an installed tool offline with a Terraform data folder inside workdir.

    Args:
        name (str): Installed tool name; skips the test when it is missing.
        workdir (Path): Working directory that also holds the Terraform data.
        *arguments (str): Tool arguments.
        timeout (int): Seconds before the tool is stopped.

    Returns:
        subprocess.CompletedProcess[str]: The finished tool and its text output.
    """
    offline = {
        "ARM_ENABLE_PREFLIGHT": "false",
        "ARM_SKIP_PROVIDER_REGISTRATION": "true",
        "CHECKPOINT_DISABLE": "1",
        "TF_DATA_DIR": str(workdir / ".terraform"),
        "TF_IN_AUTOMATION": "1",
    }
    command = [executable(name), *arguments]
    return _complete(command, workdir, os.environ | offline, timeout)


def run_isolated(
    name: str, folder: Path, *arguments: str, timeout: int
) -> subprocess.CompletedProcess[str]:
    """Run an installed tool without inherited credentials, CLI config or account.

    Args:
        name (str): Installed tool name; skips the test when it is missing.
        folder (Path): Working directory that also holds every tool setting.
        *arguments (str): Tool arguments.
        timeout (int): Seconds before the tool is stopped.

    Returns:
        subprocess.CompletedProcess[str]: The finished tool and its text output.
    """
    # Do not inherit credentials, a user's Terraform CLI config or Azure CLI context.
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(("ARM_", "AZURE_", "TF_"))
    }
    cli_config = folder / "offline.tfrc"
    cli_config.write_text("disable_checkpoint = true\n", encoding="utf-8")
    environment.update(
        ARM_ENABLE_PREFLIGHT="false",
        ARM_SKIP_PROVIDER_REGISTRATION="true",
        ARM_USE_CLI="false",
        ARM_USE_MSI="false",
        ARM_USE_OIDC="false",
        AZURE_CONFIG_DIR=str(folder / ".azure"),
        CHECKPOINT_DISABLE="1",
        TF_CLI_CONFIG_FILE=str(cli_config),
        TF_DATA_DIR=str(folder / ".terraform"),
        TF_IN_AUTOMATION="1",
    )
    return _complete([executable(name), *arguments], folder, environment, timeout)


def runner(timeout: int, *, isolated: bool = False) -> Run:
    """Return a test module's tool runner with its timeout bound.

    Args:
        timeout (int): Seconds before each tool is stopped.
        isolated (bool): Whether to drop inherited credentials and tool settings.

    Returns:
        Run: ``run`` or ``run_isolated`` with the timeout bound.
    """
    return functools.partial(run_isolated if isolated else run, timeout=timeout)


def composition(name: str) -> Path:
    """Return the source folder of one delivery infrastructure composition."""
    return Path(__file__).resolve().parents[4] / "packages/delivery/infra" / name


def ok(result: subprocess.CompletedProcess[str]) -> str:
    """Assert that a tool succeeded and return its standard output."""
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    return result.stdout


def relocate(source: Path, target: Path) -> Path:
    """Copy a composition to target, assert the copy is byte-identical, return it.

    Args:
        source (Path): The composition folder in this repository.
        target (Path): A fresh folder outside the repository.

    Returns:
        Path: The target folder.
    """
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(".terraform"))
    assert _digests(target) == _digests(source)
    return target


def _digests(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file() and ".terraform" not in path.parts
    }


def self_contained_sources(
    relocated: Path, messages: Mapping[str, str]
) -> tuple[str, str]:
    """Assert both sources stand alone and share every guard message.

    Args:
        relocated (Path): The relocated composition folder.
        messages (Mapping[str, str]): Guard messages both languages must state.

    Returns:
        tuple[str, str]: The main Bicep source and all Terraform files joined.
    """
    bicep = (relocated / "bicep/main.bicep").read_text(encoding="utf-8")
    terraform = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((relocated / "terraform").rglob("*.tf"))
    )
    assert not list(relocated.rglob("*.tfstate*"))
    assert "module " not in bicep
    assert 'module "' not in terraform
    assert 'version = ">= 2.13.0, < 3.0.0"' in terraform
    for forbidden in ("azapi_resource_action", 'response_export_values = ["*"]'):
        assert forbidden not in terraform
    variables = (relocated / "terraform/variables.tf").read_text(encoding="utf-8")
    for message in messages.values():
        assert message in bicep, message
        assert message in variables, message
    return bicep, terraform


def shared_resource_types(bicep: str, terraform: str) -> set[str]:
    """Assert both sources declare the same resource types and return them."""
    declared = set(RESOURCE_TYPES.findall(bicep))
    assert declared == set(RESOURCE_TYPES.findall(terraform))
    return declared


def bicep_network(network: Network | None) -> str:
    """Return a Bicep private endpoint for a subnet and zone, or null."""
    if network is None:
        return "null"
    return f"{{ subnetId: '{network[0]}', privateDnsZoneId: '{network[1]}' }}"


def terraform_network(network: Network | None) -> dict[str, str] | None:
    """Return a Terraform private endpoint for a subnet and zone, or None."""
    if network is None:
        return None
    return {"subnet_id": network[0], "private_dns_zone_id": network[1]}


def assert_bicep_clean(folder: Path, run: Run) -> None:
    """Assert every Bicep source is formatted and main.bicep lints without output."""
    clean_build(folder, run, build=False)


def build_bicep(folder: Path, run: Run) -> str:
    """Return the ARM JSON compiled from main.bicep without restoring modules."""
    return ok(run("bicep", folder, "build", "main.bicep", "--no-restore", "--stdout"))


def clean_build(folder: Path, run: Run, *, build: bool = True) -> str:
    """Assert the Bicep sources are clean and return main.bicep's ARM JSON.

    Every format, lint and build call is a separate read-only process, so they
    overlap; process startup dominates their cost.

    Args:
        folder (Path): Folder that holds main.bicep.
        run (Run): The test module's tool runner.
        build (bool): Whether to compile main.bicep as well.

    Returns:
        str: The compiled ARM JSON, or an empty string when build is False.
    """
    sources = sorted([*folder.rglob("*.bicep"), *folder.rglob("*.bicepparam")])

    def formatted(source: Path) -> str:
        return ok(run("bicep", folder, "format", str(source), "--stdout"))

    with ThreadPoolExecutor(max_workers=SNAPSHOT_WORKERS) as pool:
        lint_call = pool.submit(
            run, "bicep", folder, "lint", "main.bicep", "--no-restore"
        )
        build_call = pool.submit(build_bicep, folder, run) if build else None
        for source, rendered in zip(sources, pool.map(formatted, sources), strict=True):
            assert rendered == source.read_text(encoding="utf-8"), source.name
        lint = lint_call.result()
        template = "" if build_call is None else build_call.result()
    assert ok(lint) == ""
    assert lint.stderr == ""
    return template


def snapshot(
    folder: Path, run: Run, parameters: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, dict[str, object]]]:
    """Evaluate a parameters file and its template offline with bicep snapshot.

    Bicep 0.49 rejects guard functions that call fail() inside .bicepparam files
    (BCP452), so guards are evaluated as template variables instead. The
    generated snapshot file is read and removed.

    Args:
        folder (Path): Working directory that holds the parameters file.
        run (Run): The test module's tool runner.
        parameters (str): The .bicepparam path, relative to folder.

    Returns:
        tuple[subprocess.CompletedProcess[str], dict[str, dict[str, object]]]: The
            finished tool and the evaluated template outputs; empty when it failed.
    """
    result = run("bicep", folder, "snapshot", parameters, "--mode", "overwrite")
    source = folder / parameters
    generated = source.with_name(f"{source.stem}.snapshot.json")
    outputs: dict[str, dict[str, object]] = {}
    if generated.is_file():
        outputs = json.loads(generated.read_text(encoding="utf-8")).get("outputs", {})
        generated.unlink()
    else:
        assert result.returncode != 0, f"bicep snapshot wrote no {generated.name}"
    return result, outputs


def evaluate(
    folder: Path, run: Run, imports: str, expressions: Mapping[str, str], name: str
) -> tuple[subprocess.CompletedProcess[str], dict[str, object]]:
    """Evaluate named Bicep expressions offline as template variables.

    Args:
        folder (Path): Folder that holds the templates the imports refer to.
        run (Run): The test module's tool runner.
        imports (str): Bicep import lines for the guard functions.
        expressions (Mapping[str, str]): Bicep expressions by variable name.
        name (str): File stem for the generated template and parameters file.

    Returns:
        tuple[subprocess.CompletedProcess[str], dict[str, object]]: The finished
            tool and each evaluated value by name; empty when evaluation failed.
    """
    # Every variable is an output, so the snapshot evaluates and returns it.
    body = "".join(
        f"var {key} = {expression}\noutput {key} object = {{ value: {key} }}\n"
        for key, expression in expressions.items()
    )
    (folder / f"{name}.bicep").write_text(imports + body, encoding="utf-8")
    (folder / f"{name}.bicepparam").write_text(
        f"using './{name}.bicep'\n", encoding="utf-8"
    )
    result, outputs = snapshot(folder, run, f"{name}.bicepparam")
    missing = sorted(set(expressions) - set(outputs))
    # A compiler that exits 0 without outputs must not read as an empty pass.
    assert result.returncode != 0 or not missing, (
        f"bicep snapshot succeeded without outputs for {missing}; "
        f"requires Bicep >= {'.'.join(map(str, BICEP_FLOOR))}"
    )
    values = {key: output["value"] for key, output in outputs.items()}
    return result, values


def rejection(name: str) -> str:
    """Return the snapshot error prefix for a guard that failed in variable name."""
    return f"The template variable '{name}' is not valid: "


def rejections(
    folder: Path, run: Run, imports: str, expressions: Mapping[str, str]
) -> dict[str, str]:
    """Assert every expression fails alone as its own guard and return each stderr.

    The snapshot stops at the first failing variable, so each case gets its own
    template; a case that evaluates, or fails for another reason, is reported.

    Args:
        folder (Path): Folder that holds the templates the imports refer to.
        run (Run): The test module's tool runner.
        imports (str): Bicep import lines for the guard functions.
        expressions (Mapping[str, str]): Bicep expressions by variable name.

    Returns:
        dict[str, str]: The standard error of each rejected case by name.
    """

    def one(key: str) -> tuple[str, subprocess.CompletedProcess[str]]:
        result, _ = evaluate(
            folder, run, imports, {key: expressions[key]}, f"rejected-{key}"
        )
        return key, result

    with ThreadPoolExecutor(max_workers=SNAPSHOT_WORKERS) as pool:
        results = dict(pool.map(one, expressions))
    wrong = "".join(
        f"{expressions[key]} was accepted; expected a guard failure\n"
        if result.returncode == 0
        else f"{expressions[key]} did not fail its own guard: {result.stderr}\n"
        for key, result in results.items()
        if result.returncode == 0 or rejection(key) not in result.stderr
    )
    assert not wrong, wrong
    return {key: result.stderr for key, result in results.items()}


def build_examples(folder: Path, run: Run) -> None:
    """Assert both examples compile and pass the template's guards offline."""

    def check(example: str) -> None:
        ok(run("bicep", folder, "build-params", example, "--no-restore", "--stdout"))
        ok(snapshot(folder, run, example)[0])

    # Each example writes only its own snapshot file, so they overlap safely.
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(check, ("tests/dev.bicepparam", "tests/prod.bicepparam")))


def guarded(variables: Mapping[str, object]) -> set[str]:
    """Return the template variables that keep a Bicep require guard."""
    return {
        name for name, value in variables.items() if "__bicep.require" in str(value)
    }


def rejected_example(
    example: Path, run: Run, pattern: str, replacement: str, *, flags: int = 0
) -> str:
    """Rewrite one match in an example, assert Bicep rejects it, return stderr.

    A type or constraint error fails build-params; a value that compiles must
    then fail one of the template's own guards when the snapshot evaluates it.

    Args:
        example (Path): The example parameter file to copy.
        run (Run): The test module's tool runner.
        pattern (str): Regular expression that must match exactly once.
        replacement (str): Replacement for the first match.
        flags (int): Regular-expression flags.

    Returns:
        str: The standard error of the failing compile or snapshot.
    """
    text = example.read_text(encoding="utf-8")
    unsafe_text, replaced = re.subn(pattern, replacement, text, count=1, flags=flags)
    assert replaced == 1
    unsafe = example.with_name("unsafe.bicepparam")
    unsafe.write_text(unsafe_text, encoding="utf-8")
    compiled = run(
        "bicep", unsafe.parent, "build-params", unsafe.name, "--no-restore", "--stdout"
    )
    if compiled.returncode != 0:
        return compiled.stderr
    result, _ = snapshot(unsafe.parent, run, unsafe.name)
    assert result.returncode != 0
    assert _GUARD_FAILURE in result.stderr, result.stderr
    return result.stderr


def assert_bicep_guards(
    folder: Path,
    run: Run,
    imports: Sequence[str],
    cases: Sequence[Case],
    messages: Mapping[str, str],
    *,
    extra: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Assert accepted guard cases evaluate and each rejected case fails by name.

    Args:
        folder (Path): The relocated Bicep folder that holds main.bicep.
        run (Run): The test module's tool runner.
        imports (Sequence[str]): Guard functions imported from main.bicep.
        cases (Sequence[Case]): Bicep expressions and their message key or None.
        messages (Mapping[str, str]): Guard messages by key.
        extra (Mapping[str, str] | None): Further named expressions evaluated with
            the accepted cases.

    Returns:
        dict[str, object]: The evaluated accepted cases and extras by name.
    """
    header = f"import {{ {', '.join(imports)} }} from './main.bicep'\n"
    accepted = {
        f"case{index}": expression
        for index, (expression, error) in enumerate(cases)
        if error is None
    }
    rejected = {
        f"case{index}": expression
        for index, (expression, error) in enumerate(cases)
        if error is not None
    }
    # Accepted and rejected cases use distinct files, so they evaluate together.
    with ThreadPoolExecutor(max_workers=1) as pool:
        accepted_call = pool.submit(
            evaluate, folder, run, header, accepted | dict(extra or {}), "accepted"
        )
        stderr = rejections(folder, run, header, rejected)
        result, values = accepted_call.result()
    ok(result)
    for index, (_, error) in enumerate(cases):
        if error is not None:
            expected = rejection(f"case{index}") + messages[error]
            assert expected in stderr[f"case{index}"], expected
    return values


def assert_variable_contract(
    folder: Path,
    variables: Path,
    run: Run,
    baseline: Mapping[str, object],
    cases: Sequence[VariableCase],
    *,
    conditions: Sequence[Sequence[str]] = (),
) -> None:
    """Assert an unchanged variables.tf alone accepts and rejects every case.

    Args:
        folder (Path): A fresh folder for the provider-free Terraform test.
        variables (Path): The composition's variables.tf.
        run (Run): The test module's tool runner.
        baseline (Mapping[str, object]): Valid inputs that each case overrides.
        cases (Sequence[VariableCase]): Overrides and the variable that must fail.
        conditions (Sequence[Sequence[str]]): Assert conditions for each case, in
            case order; empty when no case asserts anything.
    """
    # The unchanged variables.tf alone proves input validation, not AzAPI schemas.
    shutil.copyfile(variables, folder / "variables.tf")
    (folder / "inputs.auto.tfvars.json").write_text(
        json.dumps(baseline), encoding="utf-8"
    )
    checks = conditions or [()] * len(cases)
    for index, (case, asserted) in enumerate(zip(cases, checks, strict=True)):
        # One file per case: a failed run skips the later runs of its own file.
        (folder / f"case{index}.tftest.hcl").write_text(
            _contract_run(index, case, asserted), encoding="utf-8"
        )
    ok(run("terraform", folder, "validate", "-json"))
    result = run("terraform", folder, "test", "-no-color")
    failed = "".join(
        _failed_case(int(index), cases[int(index)])
        for index in _FAILED_CASE.findall(result.stdout)
    )
    assert result.returncode == 0, f"{failed}{result.stdout}\n{result.stderr}"
    assert f"Success! {len(cases)} passed, 0 failed." in result.stdout, result.stdout
    assert not list(folder.glob("*.tfstate*"))


def _contract_run(index: int, case: VariableCase, conditions: Sequence[str]) -> str:
    overrides, failure = case
    # JSON scalars, lists, objects and null are valid HCL expressions.
    assignments = "".join(
        f"    {key} = {json.dumps(value)}\n" for key, value in overrides.items()
    )
    expected = f"  expect_failures = [var.{failure}]\n" if failure else ""
    assertions = "".join(
        f"  assert {{\n    condition = {condition}\n"
        f'    error_message = "case{index} must satisfy this condition."\n  }}\n'
        for condition in conditions
    )
    return (
        f'run "case{index}" {{\n  command = plan\n'
        f"  variables {{\n{assignments}  }}\n{expected}{assertions}}}\n"
    )


def _failed_case(index: int, case: VariableCase) -> str:
    overrides, failure = case
    outcome = f"var.{failure} to fail" if failure else "success"
    return f"case{index} expected {outcome} for {json.dumps(overrides)}\n"


def init_from_mirror(
    folder: Path, run: Run, *options: str, reason: str = MIRROR_SKIP_REASON
) -> None:
    """Initialize Terraform from the provisioned AzAPI mirror, or skip without one.

    Args:
        folder (Path): The relocated Terraform folder.
        run (Run): The test module's tool runner.
        *options (str): Extra init options placed before the plugin folder.
        reason (str): Skip reason when no mirror is configured.
    """
    mirror = os.environ.get("CONTAINER_APPS_AZAPI_MIRROR")
    if not mirror:
        pytest.skip(reason)
    plugins = Path(mirror).resolve(strict=True)
    assert plugins.is_dir()
    # -plugin-dir limits init to the operator-provisioned local mirror.
    ok(
        run(
            "terraform",
            folder,
            "init",
            "-backend=false",
            "-input=false",
            *options,
            f"-plugin-dir={plugins}",
        )
    )


def mock_plans(folder: Path, run: Run) -> str:
    """Validate an initialized module, run its mocked plans, return the output."""
    ok(run("terraform", folder, "validate", "-json"))
    output = ok(run("terraform", folder, "test", "-no-color"))
    assert not list(folder.glob("*.tfstate*"))
    return output


def mirror_plans(folder: Path, run: Run, *options: str) -> str:
    """Initialize from the AzAPI mirror, validate, run mocked plans, return output."""
    init_from_mirror(folder, run, *options)
    return mock_plans(folder, run)


def assert_terraform_formatted(folder: Path, run: Run) -> None:
    """Assert every Terraform file under folder is canonically formatted."""
    ok(run("terraform", folder, "fmt", "-check", "-recursive"))


def dependencies(graph: str, start: str) -> set[str]:
    """Return every node that a Terraform graph node reaches, itself included."""
    edges: dict[str, set[str]] = {}
    for dependent, prerequisite in re.findall(r'"([^"]+)" -> "([^"]+)"', graph):
        edges.setdefault(dependent, set()).add(prerequisite)
    found: set[str] = set()
    pending = [start]
    while pending:
        resource = pending.pop()
        if resource not in found:
            found.add(resource)
            pending.extend(edges.get(resource, ()))
    return found
