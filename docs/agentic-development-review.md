# Agentic development review

Decisions and contracts for developing this repository with agents. This is a
source and workflow reference, not production, native-host, model-quality or
hosted-permission certification. Research sources are in the
[source register](sources.md).

## 1. Architecture

Keep ports-and-adapters and a stdlib-only Core. The import gate layers
Composition over Infrastructure and Application over Core, and forbids
Infrastructure importing Application, matching the
[architecture contract](../.agents/knowledge-base/architecture.md).

## 2. Capability ownership

One canonical source, explicit selections, fixed context budgets and
no-overwrite composition. Never copy installed skills back into source or
refresh ownership hashes to hide drift.

## 3. Docstrings and decorators

Docstrings describe behavior: constraints, effects, failures and return shapes.
Parameter count alone does not justify sections.
[Python guidance](../packages/backend/.apm/skills/kit-python-service/SKILL.md)
owns examples and the checker. Use typed decorators only for demonstrated
cross-cutting duplication, preserving signatures, metadata, exceptions and async
semantics.

## 4. Roles

`kit-orchestrator` and `kit-debug` are the primary agents. Implementation,
test-authoring, refactoring and review roles are hidden bounded workers. DevOps
work uses the `kit-devops-implementer` worker and the `kit-infra-reviewer`
verifier, not a second coordinator. See
[native roles](../packages/shared/.apm/skills/kit-agent-runtime/references/native-roles.md).

Development workers receive scoped assignments, never an application's
credentials or model-selected permissions. Keep a single dependency chain
with one owner. For independent investigations use a fixed fan-out, merge
evidence by root cause and test the combined change. For an application,
use the [routing table](../packages/ai/.apm/skills/kit-agent-systems/references/patterns-and-frameworks.md#route-a-request):
the manager requests one read-only tool at a time, while the fixed fleet
has two known branches and no recursive worker dispatch. Neither design
needs a general-purpose peer-to-peer swarm.

For long-running development, [checkpoint the assignment](../packages/shared/.apm/skills/kit-subagent-delivery/references/delivery.md#checkpoints-and-coordinator-restart)
after each verified milestone. A new coordinator checks current ownership,
the diff, remaining budget and fresh test output before restarting a worker.
Neither a transcript nor an old approval grants new authority. A provider
background response tracks one inference, not a coding session or a durable
application workflow. For work that must survive API restarts, use the
[application job contract](../packages/runtime/docs/ai.md#resumable-jobs).

## 5. Logging and toolchain

Stdlib logging at the owning boundary: diagnostics to stderr, results to stdout,
no credentials, no duplicate exception logging. Ruff lints and ty type-checks.
[ruff.toml](../ruff.toml) selects every Ruff linter, relies on Ruff's default
rules or records why a linter is not selected; preview DOC rules are selected
by exact code.

## 6. New projects

The [new-project prompt](../packages/shared/.apm/prompts/kit-new-project.prompt.md)
reuses the bootstrap, conventions, architecture and verification skills. There
is no separate scaffolding engine or principle-specific reviewer roster.

## 7. Development loop

1. Identify the outcome, owning source, callers, rules and nearest proving check.
2. Plan observable acceptance and negative cases. Delegate only independent,
   substantial work with disjoint paths and stop conditions.
3. Reproduce a defect, keep its failing test, fix the cause.
4. Run focused deterministic checks before independent review.
5. Challenge each finding with a concrete failure scenario; separate defects
   from preferences. Do not settle test-versus-reviewer disagreements by vote.
6. Audit owned outputs before refreshing them. Before handoff run `task check`
   and the gates covering the touched paths, plus `task apm:smoke` after
   APM-facing changes; the full `task verify` belongs to CI and the operator.
7. Report exact evidence and unavailable checks. Completion is not approval to
   stage, publish, merge, deploy or change hosted settings.

Owners: [planning](../packages/shared/.apm/skills/kit-change-plan/SKILL.md),
[delegation](../packages/shared/.apm/skills/kit-subagent-delivery/SKILL.md),
[review](../packages/shared/.apm/prompts/kit-review-change.prompt.md),
[feedback](../packages/shared/.apm/skills/kit-feedback-loop/SKILL.md),
[verification](../packages/shared/.apm/skills/kit-verify-change/SKILL.md).
Record durable failures as regressions, not more always-on prose.

### Fast feedback and context ownership

The everyday loop is one behavior, its owning source and a focused test. Use
`task test -- <path> -n 0` for a small scope and `--lf` while fixing failures.
The [command matrix](../PROJECT.md#commands) is authoritative; there is no
other gate registry or mandatory checklist runner.

Root instructions stay short. Path-scoped instructions carry language rules;
skills supply procedures only when selected. The session hook checks whether
`AGENTS.md`, `PROJECT.md` and `llms.txt` exist; it does not read or inject
their contents. The edit hook groups changed in-checkout Python files and
templates by applicable check, with one deadline and capped diagnostics.
Neither hook installs tools, invokes a model, scans the
whole catalog or grants permission. Native host timeouts bound them.

Use a worker when a substantial independent slice benefits from separate
context, not for every lookup or test invocation. Give it an explicit write set
and return only changes, evidence and blockers. Do not add user-global skills,
MCP services or duplicate instructions to make this repository appear more
capable. Parent, user and plugin customizations add context that repository
budgets do not measure or control.

Selective customization, cached tool environments and focused tests are
grounded in the [source register](sources.md); they do not establish a
model-quality or development-time improvement without measured comparable
tasks.

## 8. Enforced contracts

The tests are the evidence.

| Boundary | Required behavior |
| --- | --- |
| [Filesystem capture](../src/agent_kit/infrastructure/catalog.py), [provenance](../src/agent_kit/application/provenance/hashes.py) | Surface read failures; never attest missing or placeholder bytes |
| [Composition](../src/agent_kit/application/catalog/planning.py) | Reject generated-selection collisions before publication |
| [Release products](../scripts/checks/release.py) | Reject unsafe checksum paths, incomplete archives, case-changed entry points |
| [Review package](../packages/shared/.apm/skills/kit-agent-runtime/assets/review_package.py) | Require acceptance criteria; reject traversal, including rename sources |
| [Native rendering](../scripts/render_native.py) | Reject aliases, unowned collisions, edited output, extra roles |
| [Session entry](../scripts/checks/native.py) | Advisory only; no installs or authorization |
| [CI governance](../scripts/checks/governance/__init__.py) | Audit before install; reject weakened ref, review, status, timeout contracts |
| [Template checks](../tests/guards/test_template_toolchains.py) | Resolve symbols in their declared module |
| [YAML checks](../tests/guards/test_structured_templates.py) | Compare decoded key identity |
| [Feedback loop](../packages/shared/.apm/skills/kit-feedback-loop/SKILL.md) | COMPLETE, ITERATE and BLOCKED differ; missing access is not a pass |

## 9. Evaluation

[Repository evaluation cases and instructions](../tests/evals/README.md) define
synthetic positive, negative and boundary tasks; the cases are not
observations. The checker validates result completeness only: it does not run a
model, authenticate observations or prove an improvement. For behavior claims,
compare baseline and candidate in the named host and version, use held-out
cases where possible, and report all attempts. Unknown evidence remains
unverified. No unreviewed auto-tuning, paid run or production data. Record
resource limits and execution budgets alongside model and host versions;
report infrastructure failures separately without dropping failed attempts.

## 10. Evidence levels

| Evidence | Establishes | Does not establish |
| --- | --- | --- |
| Primary documentation | Contract at retrieval time | Support in an older pinned runtime |
| Source inspection | Configuration and code paths | Successful execution |
| Deterministic tests | Tested outcomes | Every environment or model |
| Real APM smoke | Install, compile, audit, delivered bytes | IDE discovery, prompts, MCP auth |
| Named native session | Observed host/version behavior | Other hosts or accounts |
| Hosted operator check | Actual protection | Enforcement from committed YAML |

## 11. Host and operator boundaries

Every role can read and run offline checks. Reviewers get no edit or delegation
tools, but a shell can still write files or reach the network; tool lists are
not a sandbox. Copilot and Claude differ in discovery, hooks and permissions;
extension agents are not ours to hide (see [editor setup](editor.md)).
Publication, required checks, bypasses, tags and authentication are operator
work: see [GitHub setup](github-setup.md), [compatibility](compatibility.md) and
[verification](verification.md).

## 12. Verification and execution notes

- Report exact gate output and any unavailable host or hosted check.
- Worker path assignments are not filesystem isolation. Keep scratch work in an
  explicit disposable directory outside the repository and clean only named,
  owned artifacts.
