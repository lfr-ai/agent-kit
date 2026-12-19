# Tests

Every test lives in one tier; `tests/conftest.py` marks it from its directory.
The marker descriptions in `pytest.ini` name where each tier runs.

| Stage | Runs |
| --- | --- |
| Per edit | Run the nearest proving test with `task test -- <file-or-node>` |
| `task check` | Fixes, types, imports, `unit` and `property` tests not marked `slow` |
| Commit hooks | Hygiene, secrets, lint and configuration checks; no pytest run. See [hook stages](../docs/devtools.md#hooks-and-runtimes). |
| `task verify` and CI | Every static gate and every tier, including `guards`, `integration` and `slow`, with coverage |
| CI only | OS and Python matrix, APM smoke, CodeQL, dependency review, Scorecard |

| Tier | Path | Marker | Scope |
| --- | --- | --- | --- |
| Unit | `tests/unit/<layer>/` | `unit` | One `src/agent_kit/` layer (`core`, `application`, `infrastructure`, `composition`), in process, synthetic inputs |
| Unit, runtime | `tests/unit/runtime/` | `unit` | The `platform_kit_runtime` package under `packages/runtime/`, in process |
| Unit, delivery | `tests/unit/delivery/` | `unit` | `packages/delivery` documents, catalog, template contracts and identity guide |
| Repository guards | `tests/guards/` | `guards` | Contracts over this repository's real files and `scripts/` checks |
| Property | `tests/property/` | `property` | Hypothesis invariants (paths, hashing, selection) |
| Integration | `tests/integration/` | `integration` | Repository script process boundaries and composition/provenance behavior over synthetic or repository sources |
| Integration, runtime | `tests/integration/runtime/` | `integration` | Runtime facades, offline SDK/HTTP flows and the installed wheel |
| Integration, delivery | `tests/integration/delivery/` | `integration` | Imported shell gates, package relocation and the Azure bootstrap CLI |
| Integration, delivery IaC | `tests/integration/delivery/infra/` | `integration` | One `test_<module>.py` per `packages/delivery/infra/<module>`, sharing the `iac.py` harness; tool-backed cases skip when Terraform or Bicep is not installed and fail when Bicep is older than 0.49.2 |
| Integration, starter | `tests/integration/starter/` | `integration` | Copier generation, rendered IaC, environments, deploy pipelines and the generated service |

Unit layer folders follow the `src/agent_kit/` layers; a layer without
unit tests has no folder. A subfolder replaces a shared file-name prefix only
when it mirrors one source area (`starter/`, `delivery/infra/`); feature tests
over a layered package, such as `runtime/`, and the cross-cutting
`guards/` stay flat. Guards read the real repository, so they change whenever a
capability or document does; they run in `task verify` and CI, and you run the
touched guard file directly while editing. Importlib mode loads test modules without adding their
directories to the import path. `pytest.ini` explicitly adds the repository root
for `scripts` and `tests` helpers, and `packages/delivery` for `delivery_tools`.
The `source_root` fixture builds a complete synthetic source tree in `tmp_path`.

The released APM CLI boundary is exercised separately by `task apm:smoke`
([`scripts/apm_smoke.py`](../scripts/apm_smoke.py)), not by pytest. It tests
composed source-package delivery, not resolution of a published profile
dependency closure; see [compatibility](../docs/compatibility.md#package-boundaries).
The deadline for each vendor command and how to change it are described in
[smoke process boundaries](../docs/compatibility.md#smoke-process-boundaries).
Synthetic process regressions cover timeout cleanup
of a launcher and child, output streaming, fixture isolation, and closed stdin
for the smoke runner, adapter, and verifier; they do not certify a native agent
session.
The cleanup timing assertion starts after the fixture child is ready, excluding
cold interpreter startup. Real-tool feedback-content tests use a test-local
deadline; separate deterministic tests enforce the production budget.
The process-boundary tests also assert that `python -m agent_kit` has no public
entry point.
[Capability evaluation cases](evals/README.md) additionally describe observed
agent behavior; they are not pytest cases or pre-filled passing model results.

## Running

```powershell
task test                         # every tier in parallel, matching CI
task test -- tests/unit           # one tier or file, using pytest selectors
task test -- tests/unit/core -n 0 # small scope without worker startup
task test -- --lf                 # rerun failures during the current iteration
task test -- tests/integration    # process and end-to-end tier
task test -- tests/guards/test_context_budget.py  # the guard covering a touched file
task test -- -m "not integration and not guards and not slow"  # fast tier
task check                        # fixes, types, imports, fast unit and property
task check -- tests/guards/test_context_budget.py  # inner loop plus one guard file
task verify -- tests              # every tier with enforced branch coverage
uv run --locked tox -e 3.14       # isolated environment for one interpreter
```

`slow` marks guards that copy or install whole profiles (capability coverage,
consumer roles, profile budgets, the CLI-template run). They stay in
`task test`, `task verify` and CI; only `task check` skips them. Mark a test
`slow` only when it costs seconds per case and an always-run gate still
executes it.

The runtime wheel tests build offline. If they report a missing `uv-build`
cache entry, use the [CI-matched uv version](../docs/dependency-security.md)
or run `uv build --package platform-kit-runtime --out-dir <temporary-directory>`
once while online to cache the pinned backend. Rerun the failed tests offline;
do not disable their offline checks.

Start with the nearest proving test, not the full matrix. Parameterize only
meaningfully different contracts; reuse a module-scoped rendered fixture for
read-only assertions instead of copying the complete catalog for each case.
Keep filesystem isolation for mutation tests. Use `--durations=10` on a scoped
run before changing scheduling or declaring a test slow. A speed improvement
must preserve the same required final outcomes, not remove negative cases.

Each unmarked `unit`, `property` or `guards` test must finish setup, call and teardown
within 60 seconds. `tests/conftest.py` lists offenders after every run and fails
an otherwise passing run when `CI=true`. Fix an offender by cutting process
launches (one Terraform test file with a `run` block per case, one Bicep build
per parameter set, cached Copier renders, shared read-only trees), or mark it
`slow` under the rule above. A module- or session-scoped fixture's setup counts
against the first test that uses it and its teardown against the last, so keep
shared trees cheap to build or mark their module `slow`. Session-scoped starter
renders and the synthetic update repository are built once per run and shared
by every xdist worker (`build_once` in `tests/integration/starter/rendering.py`);
Copier's per-file Git index sync is skipped there because no repository holds
those trees. `task verify -- tests`
also lists the 25 slowest tests over 5 seconds. pytest stops itself after 150
minutes locally or 75 minutes in CI, 15 minutes before the gate's kill (which
also allows the 30-minute workload wait below), so the summary of every failure
and the durations still print (exit code 2); the coverage report does not. Idle
xdist workers take queued tests from busy ones (`--dist=worksteal`), because
durations range from milliseconds to minutes.
With compact progress, pytest prints the failing node ID and phase immediately;
the traceback and coverage summary still follow at the end. Parallel static
gates also print failures as they finish, without cancelling the other gates.

`pytest.ini` owns discovery, markers, and strictness (`strict = true` for config,
markers, unique parametrization ids, and xfail; warnings as errors). Only failed
tests keep their `tmp_path` directories (`tmp_path_retention_policy = failed`),
because IaC tests copy provider binaries. Coverage settings live in
`.coveragerc`; subprocesses started by integration tests are measured too.

Run verification, tox, and all-file hooks sequentially in a shared checkout.
`task verify`, test-running pytest controllers, and `task apm:smoke` share a
workload slot for the same user and temporary directory: the lock file
`agent-kit-pytest.lock` in `%TEMP%` on Windows (`agent-kit-pytest-<uid>.lock`
on POSIX). A run that finds the slot taken prints `Waiting up to 1800 s ...`
and queues behind the other workload. If the slot is still taken after
1800 seconds, pytest exits 4, and `task verify` and `task apm:smoke` exit 1.
Nested cooperating subprocesses inherit their
owner's slot and serialize with siblings; query-only runs (`--collect-only`,
`--fixtures`, `--markers`) skip it. The operating system releases the lock
when its owner exits, but a child can continue if the owner's 30-minute child
wait times out or the owner is forcibly killed. Join children before the owner
scope ends. Uncooperative commands, pytest processes that do not take the
workload slot,
and independent processes using different temporary directories are not
controlled. pytest-cov erases the checkout's coverage files before the pytest
lock is taken, so still start only one direct `--cov` run per checkout at a time.
Preserve the complete output of a failed run before retrying; a passing retry
does not identify the original failure. `-n auto` (used by `task test` and `task check`)
and the test gate of `task verify` size workers to the machine: every CPU when
`CI=true`; locally one CPU fewer than available and at most one worker per
4 GB of physical memory, but at least two (capped at the CPU count), or two
when memory cannot be read. The memory budget keeps workers and their
Bicep, Terraform, uv and Copier children from paging the editor out or failing
new processes with WinError 1455 (paging file too small). Set
`AGENT_KIT_TEST_WORKERS` to a positive integer to override the count, also in
CI. The static stage of `task verify` runs that many gates at once. Plain
pytest runs stay serial; use `-n 0` with `task test` for a small test selection.

## Adding a test

- Put it in the tier and layer of the behavior it proves; name files `test_*.py`.
- Assert observable behavior (exit codes, findings, written bytes), not internals.
- Add a negative case for every new validation rule.
- Keep tests deterministic: no network, no sleeps, `tmp_path` for all writes.
