# Research and provenance

Toolkit source was written for this repository; no company application files,
proprietary prompts or third-party skill bodies were copied. Each dated section
lists the primary sources checked and the constraint applied. Current web
documentation is upgrade evidence, not proof of behavior in a pinned version.

## Pins

| Item | Pin | Note |
| --- | --- | --- |
| APM CLI | 0.39.4 | Published 2026-12-02 ([PyPI](https://pypi.org/project/apm-cli/0.39.4/)); pinned after the 14-day cooldown (2026-12-16). Later releases (0.40.x, 0.41.0, 0.42.0) are inside the cooldown. Its [release notes](https://github.com/microsoft/apm/releases/tag/v0.39.4) cover sibling-skill link rendering, `apm pack` MCP passthrough keys and MCP environment references. It writes lock version 4 and reads versions 1 to 4. The lock is audited before synchronization. The local-owner ledger limitation is documented in [compatibility](compatibility.md#legacy-deployment-ledger-recovery). |
| Actions, hooks, images | Commit SHA or digest | Resolved from release/tag metadata, not version names; pre-commit runs `actionlint` and `zizmor` |
| `filelock`, `setuptools` | 4.3.1, 84.1.0 | At or above the advisory-fix releases filelock 4.3.0 (resolved 2026-12-07) and setuptools 84.1.0 (resolved 2026-10-24); locks are audited before sync, and security fixes skip the cooldown |
| Pydantic, Polars | Consumer lock | Backend capability guidance only; the toolkit resolves Pydantic 2.13.5 transitively and does not install Polars |

The [pinned artifact uploader](https://github.com/actions/upload-artifact/blob/v7.0.2/README.md)
preserves hierarchy for multiple paths, so release staging flattens the verified
inventory before upload.

## Agent routing and parallel execution, 2026-12-18

- [Microsoft-Decision-1.1](https://learn.microsoft.com/en-us/azure/foundry/foundry-models/how-to/use-foundry-models-microsoft-decision)
  and the linked [Choice specification](https://docs.typesafe.ai/primitives/choice.md):
  send application-owned questions and approved state to System One. Use
  `probabilities[choice]` to abstain, not the separate confidence value.
  [Azure OpenAI Decisions](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/decisions)
  is not the same interface. A probability does not establish permission.
- [Azure function calls](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/function-calling)
  and [v1 endpoints](https://learn.microsoft.com/en-us/azure/foundry/openai/api-version-lifecycle):
  the app executes tools and correlates responses by ID. Validate the
  returned calls even with strict schemas and parallel calls disabled.
- [Azure orchestration patterns](https://learn.microsoft.com/en-us/azure/architecture/ai-ml/guide/ai-agent-design-patterns),
  Microsoft Agent Framework [tools](https://learn.microsoft.com/en-us/agent-framework/agents/tools/function-tools),
  [loops](https://learn.microsoft.com/en-us/agent-framework/agents/looping)
  and [evaluation](https://learn.microsoft.com/en-us/agent-framework/agents/evaluation):
  distinguish manager-selected tools from code-owned fan-out. Enforce a
  hard tool limit before execution, not after an entire batch. The
  [runtime](../packages/runtime/docs/ai.md#bounded-agents) needs no new framework.
- The preprints [Towards a Science of Scaling Agent Systems](https://arxiv.org/abs/2512.08296)
  and [Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657)
  motivate testing decomposition, coordination and final verification
  separately. [When Are Parallel Subagents Effective for Coding?](https://arxiv.org/abs/2611.33893)
  reports roughly 1-5 percentage points higher hidden-test pass rates at up
  to 3.8 times the cost on randomly sampled repository-construction tasks.
  Compare at equal time **and** equal spend. These are benchmark findings,
  not predicted gains for this checkout.
- [Anthropic's research system](https://www.anthropic.com/engineering/multi-agent-research-system)
  is a vendor case study for independent searches, not a reason to parallelize
  a single trace. [Copier configuration](https://copier.readthedocs.io/en/stable/configuring/),
  [Ruff discovery](https://docs.astral.sh/ruff/configuration/) and
  [pre-commit](https://pre-commit.com/) inform separate concerns: gate hidden
  answers too, let Ruff resolve per-file configuration, and keep fast edit
  feedback distinct from staged checks and CI.

## Long-running agents and deployment, 2026-12-18

- Anthropic's [long-running harnesses](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents)
  and [agent evaluations](https://www.anthropic.com/research/demystifying-evals-for-ai-agents)
  are vendor guidance: checkpoint one verifiable milestone, resume against
  the actual workspace, and grade the resulting state over repeated trials.
  Report success at least once (`pass@k`) separately from success every
  time (`pass^k`). The [study of task length](https://arxiv.org/abs/2503.14499) and
  [time horizons](https://metr.org/time-horizons/) use human task duration
  as a difficulty measure, not a promised autonomous runtime or a worker timeout.
- [LangGraph checkpoints](https://docs.langchain.com/oss/python/langgraph/checkpointers.md)
  and [replay](https://docs.langchain.com/oss/python/langgraph/use-time-travel.md)
  can re-execute later nodes, including paid inference. [Temporal workflows](https://docs.temporal.io/workflow-definition)
  replay deterministic code from [event history](https://docs.temporal.io/workflow-execution/event);
  isolate I/O in activities. Both need an explicit recovery policy for effects
  that may have succeeded before a crash. For a fixed list of read-only
  prompts, the [runtime job contract](../packages/runtime/docs/ai.md#resumable-jobs)
  checkpoints completed steps without either framework.
- For durable waits and branching, evaluate [Durable Functions](https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-orchestrations),
  [orchestration versioning](https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-orchestration-versioning)
  and [Microsoft Agent Framework durable agents](https://learn.microsoft.com/en-us/azure/durable-task/sdks/durable-agents-microsoft-agent-framework).
  Match guidance to the released SDK, test replay of old histories and
  keep compatible workers until they drain. A checkpoint does not guarantee
  exactly-once execution of an external tool.
- [Azure Container Apps Jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs),
  [managed identities](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity)
  and [application lifecycle](https://learn.microsoft.com/en-us/azure/container-apps/application-lifecycle-management):
  run a finite worker separately from the API. Jobs do not have app revisions.
  Restore the previous image and configuration, not an API traffic weight.
  See the [worker rollout procedure](../packages/starter/DEPLOYMENT.md#agent-job-workers).

## User interaction review, 2026-12-14

- [VS Code approvals and Autopilot](https://code.visualstudio.com/docs/agents/run/approvals)
  and [AI settings](https://code.visualstudio.com/docs/agents/reference/ai-settings):
  mode and approval level are separate. New Copilot sessions use
  `chat.defaultConfiguration`; `chat.permissions.default` is Local-only.
- [VS Code subagents](https://code.visualstudio.com/docs/agents/run/subagents):
  subagent chats are read-only views. Workers return unresolved requester
  decisions to the coordinator rather than assuming an interactive surface.
- The installed VS Code 1.147.0 build
  (`8a14f0cc1b08d531eb83255ea3764ae22aa932b5`) contains the exact
  unavailable-user sentence as a host auto-answer. Its question implementation
  branches on Autopilot or `chat.autoReply`, and its schema declares
  `chat.autoReply` as an experimental window-scoped boolean. These local build
  observations supplement the public docs; they are not universal host claims.
- The inspected Copilot SDK 1.0.111-0 session records an explicit switch from
  interactive to Autopilot. The
  [repair and live acceptance steps](editor.md#questions-immediately-answer-themselves)
  distinguish persistent workspace defaults from existing session state.

## Type narrowing refresh, 2026-12-08

- [TypeIs](https://docs.python.org/3/library/typing.html#typing.TypeIs),
  [PEP 742](https://peps.python.org/pep-0742/),
  [type narrowing guide](https://typing.python.org/en/latest/guides/type_narrowing.html):
  prefer `TypeIs` for exact predicates and `TypeGuard` only for non-assignable
  or partial checks; validate once at the boundary and narrow instead of adding
  casts or checks only for the type checker. Owned by the
  [Python conventions](../packages/backend/.apm/instructions/kit-python-conventions.instructions.md)
  and [typing guide](../packages/backend/.apm/skills/kit-python-typing/references/typing.md).

## Framework and browser review, 2026-11-24

The [framework review](framework-modernization.md) records the decisions,
implementation plan and qualification limits. Public documentation and registry
metadata were retrieved without uploading repository source or starting MCP
servers. These sources are not evidence of a live deployed application.

| Source | Applied constraint |
| --- | --- |
| [Django supported releases](https://www.djangoproject.com/download/), [Python compatibility](https://docs.djangoproject.com/en/stable/faq/install/), [5.2.19 release notes](https://docs.djangoproject.com/en/5.2/releases/5.2.19/), [PyPI release metadata](https://pypi.org/pypi/Django/5.2.19/json), [6.1 release notes](https://docs.djangoproject.com/en/6.1/releases/6.1/) | Generated applications keep the supported LTS series and require its reviewed security patch; the maintainer test environment pins Django 5.2.20 in the same series. |
| [pytest-django changelog](https://pytest-django.readthedocs.io/en/latest/changelog.html), [release metadata](https://pypi.org/pypi/pytest-django/4.14.0/json) | Provision the framework test dependency explicitly instead of treating a skipped generated-Django test as qualification. |
| [Django deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/), [settings](https://docs.djangoproject.com/en/5.2/ref/settings/), [CSRF](https://docs.djangoproject.com/en/5.2/howto/csrf/), [static deployment](https://docs.djangoproject.com/en/5.2/howto/static-files/deployment/) | Preserve native settings/checks/CSRF; distinguish memory thresholds from raw-body limits and static collection from serving. |
| [DRF permissions](https://www.django-rest-framework.org/api-guide/permissions/), [authentication](https://www.django-rest-framework.org/api-guide/authentication/), [pagination](https://www.django-rest-framework.org/api-guide/pagination/), [schemas](https://www.django-rest-framework.org/api-guide/schemas/), [throttling](https://www.django-rest-framework.org/api-guide/throttling/) | DRF is optional; choose explicit permissions, bounded pagination and schema tooling. Cache-backed throttles are approximate, not an abuse-prevention boundary. |
| [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/), [proxy handling](https://fastapi.tiangolo.com/advanced/behind-a-proxy/), [CORS](https://fastapi.tiangolo.com/tutorial/cors/), [container deployment](https://fastapi.tiangolo.com/deployment/docker/) | Keep lifecycle ownership, proxy trust and middleware composition explicit; no reload server in production. |
| [Starlette middleware](https://starlette.dev/middleware/), [Uvicorn settings](https://uvicorn.dev/settings/) | Respect ASGI/contextvars behavior and verify documented middleware exists in the pinned version before replacing the runtime adapter. |
| [OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html), [DRF browser guidance](https://www.django-rest-framework.org/topics/ajax-csrf-cors/) | SameSite and CORS do not replace CSRF; login and cookie-authenticated unsafe requests need appropriate protection. |
| [Vite server options](https://vite.dev/config/server-options), [static deployment](https://vite.dev/guide/static-deploy), [environment exposure](https://vite.dev/guide/env-and-mode) | Development proxying is not production routing; browser configuration is public and preview is not a production server. |
| [Docker build practices](https://docs.docker.com/build/building/best-practices/), [Compose merge](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/), [production overrides](https://docs.docker.com/compose/how-tos/production/) | Retain digest pins, non-root builds and explicit production Compose file selection; do not accidentally apply development overrides. |
| [ACA probes](https://learn.microsoft.com/en-us/azure/container-apps/health-probes), [jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs), [secrets](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets), [ingress](https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview) | Qualify HTTP probes, host/HTTPS behavior, identity and migration jobs separately; generated resources are not an observed deployment. |
| [ACA managed identity](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity), [Bicep what-if](https://learn.microsoft.com/en-us/azure/azure-resource-manager/bicep/deploy-what-if), [PostgreSQL default privileges](https://www.postgresql.org/docs/current/sql-alterdefaultprivileges.html) | Identity selection is independent of telemetry; a Reader assignment alone does not establish preview authority. Future-object grants belong to the actual migration owner, separately from existing-table permissions. |
| [Azure PostgreSQL Entra concepts](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/security-entra-concepts), [Front Door rate limiting](https://learn.microsoft.com/en-us/azure/web-application-firewall/afds/waf-front-door-rate-limit) | Tokens, connection renewal, per-edge counters and schema privileges have distinct lifecycles and guarantees. |
| [Ansible check mode](https://docs.ansible.com/projects/ansible/latest/playbook_guide/playbooks_checkmode.html), [logging](https://docs.ansible.com/projects/ansible/latest/reference_appendices/logging.html) | Host automation is opt-in, idempotence must be tested and secret protection includes debug/diff output; no managed hosts are generated here. |
| [Copier updating](https://copier.readthedocs.io/en/stable/updating/), [configuration](https://copier.readthedocs.io/en/stable/configuring/) | Preserve answers and replayable revisions; do not add generation-time network tasks or silently overwrite update conflicts. |
| [APM security](https://microsoft.github.io/apm/enterprise/security/), [lockfile specification](https://microsoft.github.io/apm/reference/lockfile-spec/), [policy](https://microsoft.github.io/apm/enterprise/apm-policy/), [MCP security](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices) | Provenance is not trust or sandboxing. Restrict the selected package/server closure and verify behavior with the pinned CLI. |
| [Augment Cosmos skills](https://docs.augmentcode.com/cosmos/config-skills), [MCP access](https://docs.augmentcode.com/cosmos/config-mcp) | Project skill discovery does not prove native-role/hook compatibility; connection sharing and referenced-secret access require separate review. No Augment adapter or live session is implied. |
| [markdownlint MD041](https://github.com/DavidAnson/markdownlint/blob/main/doc/md041.md), [inline configuration](https://github.com/DavidAnson/markdownlint#configuration) | An externally supplied page heading justifies a file-scoped level-2 rule, not ignoring the entire PR template. |
| [VS Code instructions files](https://code.visualstudio.com/docs/agent-customization/custom-instructions), [Claude Code rules](https://code.claude.com/docs/en/memory), [markdownlint-cli2 overrides](https://github.com/DavidAnson/markdownlint-cli2#configuration) | Both hosts show an H1 after front matter, so instruction sources carry one; MD041 keeps its default options and needs no per-glob override. |

Django 5.2.19 was published on 2026-11-03, clearing the repository's dependency
cooldown; pytest-django 4.14.0 was published on 2026-08-10. Registry resolution
alone is not installation approval: a changed repository lock is audited
before synchronization.

The second research pass also checked the current
[FastAPI release notes](https://fastapi.tiangolo.com/release-notes/),
[body limits](https://fastapi.tiangolo.com/advanced/request-body-limits/),
[DRF release notes](https://www.django-rest-framework.org/community/release-notes/)
and [Django application registry](https://docs.djangoproject.com/en/5.2/ref/applications/).
New framework-native limit controls and newer Django/DRF releases are upgrade
candidates, not evidence that the existing lock supports their APIs. Preserve
the tested body-limit/error contract until an upgrade passes its boundary and
streaming regressions. Native Django apps and FastAPI routers do not require
identical internal layouts.

## Chat and Azure provider review, 2026-11-24

The [chat interfaces and Azure model providers review](framework-modernization.md#chat-interfaces-and-azure-model-providers)
distinguishes model terminology, message-based interfaces and application
conversation state. Primary documentation and LiteLLM source were reviewed
without sending prompts, credentials or repository source to a model service:

- [Foundry endpoint concepts](https://learn.microsoft.com/azure/foundry/foundry-models/concepts/endpoints)
  and [SDK overview](https://learn.microsoft.com/azure/foundry/how-to/develop/sdk-overview):
  endpoint families and deployment names are explicit contracts; SDK presence
  does not imply support for every model or operation.
- [Claude on Foundry](https://learn.microsoft.com/azure/foundry/foundry-models/how-to/use-foundry-models-claude)
  and [Claude capabilities](https://learn.microsoft.com/azure/foundry/foundry-models/concepts/claude-models):
  Anthropic Messages uses `/anthropic`, not Azure OpenAI `/openai/v1`.
  Authentication, hosting versions and parameter support require separate review.
- [Partner models](https://learn.microsoft.com/azure/foundry/foundry-models/concepts/models-from-partners):
  Mistral catalog entries differ in capabilities; a catalog label is not
  universal OpenAI API compatibility.
- [Azure OpenAI reasoning](https://learn.microsoft.com/azure/foundry/openai/how-to/reasoning):
  reasoning deployments have role and token/sampling-parameter constraints.
- [OpenTelemetry GenAI attributes](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/registry/attributes/gen-ai.md):
  provider identity describes the instrumented protocol and may differ from
  a proxy's upstream vendor. Direct routes retain `azure.ai.openai`; gateway
  traces use the compatible `openai` flavor without guessing the upstream.
- [Azure AI Inference migration](https://learn.microsoft.com/azure/foundry/how-to/model-inference-to-openai-migration):
  SDK retirement does not establish that every prior endpoint is unavailable
  or that Claude shares the replacement protocol.
- [LiteLLM v1.104.2 source](https://github.com/BerriAI/litellm/tree/v1.104.2/litellm):
  includes the Azure AI Claude dispatch branch. The reference worktree's
  hard-coded Azure OpenAI route is not general multi-provider configuration.
  Reviewing this tag is not an upgrade or certification of the gateway image.
- [LiteLLM Azure AI](https://docs.litellm.ai/docs/providers/azure_ai)
  and [Azure Anthropic](https://docs.litellm.ai/docs/providers/azure/azure_anthropic):
  confirm `azure_ai/claude-*` with an `/anthropic` base, and document Azure
  Mistral examples with a serverless `inference.ai.azure.com` base. These live
  docs also describe newer/pre-release routing; do not infer that an older
  pinned gateway supports their newer `/openai/v1` behavior. Their Claude
  key-header and token-audience examples differ from Microsoft's guidance,
  requiring actual version-specific wire/authentication qualification.
- [PEP 8 naming](https://peps.python.org/pep-0008/#naming-conventions)
  and [Protocol types](https://peps.python.org/pep-0544/):
  Python does not mandate `Port` or `Adapter` suffixes. Use intent-bearing
  symbols, actual package ownership and structural/type checks.

No LiteLLM proxy or Azure model request backs these entries.
In particular, model availability, Mistral endpoint compatibility, Claude
key headers/Entra renewal in the selected gateway release and output quality
remain deployment qualification, not deductions from static configuration.

## Windows workstation review, 2026-11-24

The [workstation decision](platform-implementation.md#windows-workstation-setup-is-not-application-deployment)
uses native tools without adding machine provisioning to the application kit.
The following official sources were retrieved without installing software or
changing any workstation:

- [Ansible Windows hosts](https://docs.ansible.com/projects/ansible/latest/os_guide/intro_windows.html)
  and [installation requirements](https://docs.ansible.com/projects/ansible/latest/installation_guide/intro_installation.html):
  distinguish a Windows target from a supported control node. Ansible's ability
  to manage hosts is not a requirement to use it for managed Azure containers.
- [WinGet Configuration overview](https://learn.microsoft.com/windows/package-manager/configuration/),
  [command reference](https://learn.microsoft.com/windows/package-manager/winget/configure)
  and [trust review](https://learn.microsoft.com/windows/package-manager/configuration/check):
  use a package list for simple installation; review DSC resources and request
  explicit operator approval before machine configuration. A state check may
  load resources; it is not a no-side-effect sandbox.
- [DSC overview](https://learn.microsoft.com/powershell/dsc/overview?view=dsc-3.0):
  declarative desired state does not require an always-running local service.
  The kit declares no DSC dependency.
- [Dev Containers](https://code.visualstudio.com/docs/devcontainers/containers#_system-requirements),
  [WSL installation](https://learn.microsoft.com/windows/wsl/install) and
  [Docker Desktop licensing](https://docs.docker.com/subscription-billing/desktop-license/):
  host prerequisites, elevation/reboots and organizational licensing remain
  separate from a reproducible container environment.
- [Dev Home retirement](https://learn.microsoft.com/windows/dev-home/):
  do not introduce the unsupported Dev Home application into a new setup.

## Infrastructure and feedback-loop review, 2026-11-16

Current official documentation was consulted for the focused cleanup, without
deploying resources or upgrading the pinned toolchain. Supported platform
features are not evidence that an existing environment is correctly configured.

| Source | Applied constraint |
| --- | --- |
| [Container Apps ingress](https://learn.microsoft.com/en-us/azure/container-apps/ingress-overview), [networking](https://learn.microsoft.com/en-us/azure/container-apps/networking), [custom domains](https://learn.microsoft.com/en-us/azure/container-apps/custom-domains-certificates) | Native ingress/TLS needs no default Front Door. Environment accessibility and app ingress differ; keep private DNS and domain ownership explicit. |
| [Azure load-balancing choices](https://learn.microsoft.com/en-us/azure/architecture/guide/technology-choices/load-balancing-overview), [Front Door WAF](https://learn.microsoft.com/en-us/azure/web-application-firewall/afds/afds-overview) | Add an edge or gateway for an actual WAF/global-routing/API-policy requirement; never replace a configured WAF with unprotected ingress silently. |
| [Container Apps secrets](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets), [GitHub Azure OIDC](https://learn.microsoft.com/en-us/azure/developer/github/connect-from-azure) | Runtime managed identities read Key Vault references; deployment federation and data-plane RBAC remain separately scoped. |
| [Terraform Azure backend](https://developer.hashicorp.com/terraform/language/backend/azurerm), [remote-state bootstrap](https://learn.microsoft.com/en-us/azure/developer/terraform/store-state-in-azure-storage), [Bicep deployment modes](https://learn.microsoft.com/en-us/azure/azure-resource-manager/templates/deployment-modes) | Separate backend bootstrap, Entra/OIDC and native blob locking; incremental Bicep does not delete omitted resources or merge omitted properties. |
| [Container Apps log options](https://learn.microsoft.com/en-us/azure/container-apps/log-options), [retention](https://learn.microsoft.com/en-us/azure/azure-monitor/logs/data-retention-archive), [OpenTelemetry](https://learn.microsoft.com/en-us/azure/azure-monitor/app/opentelemetry-enable) | Console collection owns logs; optional Insights owns traces. Avoid duplicate instrumentation/exporters. Live streaming is not retained history. |
| [Container Apps metrics](https://learn.microsoft.com/en-us/azure/container-apps/metrics), [metric alerts](https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/alerts-metric-overview), [action groups](https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/action-groups) | Use supported Requests/RestartCount metrics; reference a caller-owned Teams-capable group or create email receivers. Test real delivery separately. |
| [Activity Log](https://learn.microsoft.com/en-us/azure/azure-monitor/essentials/activity-log) | Subscription control-plane export is distinct from Entra, resource-internal and business auditing; source retention and exported-data retention differ. |
| [VS Code customization](https://code.visualstudio.com/docs/agent-customization/overview), [scoped instructions](https://code.visualstudio.com/docs/agent-customization/custom-instructions), [pytest cache](https://docs.pytest.org/en/stable/how-to/cache.html), [pre-commit](https://pre-commit.com/), [Task up-to-date checks](https://taskfile.dev/docs/guide/up-to-date) | Prefer task-relevant context and focused tests; reuse installed tool environments. Do not add caching to correctness gates without proving complete input coverage. |

The kit uses no preview metric, orchestration layer or automatic platform
detection from these sources. Native IDE discovery, cloud reachability, notification delivery and
measured developer latency need separate observed evidence.

## Feedback and hygiene review, 2026-11-04

Primary sources were fetched and checked on this date. Official documentation
describes tool contracts; vendor engineering studies supply evidence in their
reported environments, not independent certification of this repository.

| Source | Applied constraint |
| --- | --- |
| [Ruff RUF100](https://docs.astral.sh/ruff/rules/unused-noqa/), [PGH003](https://docs.astral.sh/ruff/rules/blanket-type-ignore/), [PGH004](https://docs.astral.sh/ruff/rules/blanket-noqa/) | Keep suppressions narrow and remove stale ones. These rules do not enforce an explanatory reason; the repository gate adds that contract. Preserve other tools' directives when removing a `noqa`. |
| [Ruff PLR2004](https://docs.astral.sh/ruff/rules/magic-value-comparison/) | Name behavioral values by intent and unit. Ruff covers comparisons; the existing AST checker also covers assignments, arguments and production templates. Literal test expectations remain intentional. |
| [pytest strict mode](https://docs.pytest.org/en/stable/reference/reference.html#confval-strict), [strict xfail](https://docs.pytest.org/en/stable/how-to/skipping.html#strict-parameter) | The pinned pytest 9 suite uses `strict = true`, including `strict_xfail`: unexpected xfail passes expose stale markers. Required unavailable checks remain blockers. |
| [GitHub Actions permissions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions) | Keep explicit least-privilege tokens and human publication boundaries; committed configuration is not evidence that hosted enforcement was exercised. |
| [Demystifying evaluations for agents](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) | Separate task, trial, grader and observed outcome; inspect artifacts, retain regressions and investigate grader disagreements. Vendor guidance is not a measured improvement for this kit. |
| [Infrastructure noise in coding evaluations](https://www.anthropic.com/research/infrastructure-noise) | Harness resource limits can change measured outcomes. Record the environment, budgets and infrastructure failures; do not attribute every score change to the prompt or model. The reported benchmark effects are not universal thresholds. |
| [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices#evaluation-and-iteration) | Build representative evaluations and a baseline before extensive instructions; iterate using observed task outcomes and test the models intended for use. This is vendor guidance, not evidence that this toolkit improves behavior. |

The [repository evaluation cases and run instructions](../tests/evals/README.md)
define synthetic tasks and a results format; the cases are not observations.
For behavior claims, record real runs in the named host and version, compare
baseline and candidate under the same conditions, and report all attempts.
The checker verifies record completeness only: it neither runs a model nor
authenticates observations. Consulting these sources is not a model run,
benchmark, paid provider run, native IDE certification or hosted permission
check.

## Cleanup refresh, 2026-11-03

- [PEP 257](https://peps.python.org/pep-0257/), [Google Python style](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings):
  concise behavioral docstrings; no boilerplate driven by parameter count.
- [Ruff rules](https://docs.astral.sh/ruff/rules/), [preview selection](https://docs.astral.sh/ruff/settings/#lint_explicit-preview-rules):
  all 59 linter families accounted for; DOC preview rules selected explicitly.
- [VS Code custom agents](https://code.visualstudio.com/docs/agent-customization/custom-agents),
  [file reference](https://code.visualstudio.com/docs/agents/reference/custom-agent-file-reference):
  picker visibility and model invocation are independent; extension agents
  cannot be hidden by shared role metadata.
- [uv audit](https://docs.astral.sh/uv/reference/cli/#uv-audit): JSON is a
  preview contract; the wrapper validates schema, counts and exit status.
- [functools.wraps](https://docs.python.org/3/library/functools.html#functools.wraps),
  [ParamSpec](https://docs.python.org/3/library/typing.html#typing.ParamSpec):
  wrapper metadata is not signature checking or async preservation.
- [Logging cookbook](https://docs.python.org/3/howto/logging-cookbook.html#adding-handlers-other-than-nullhandler-to-a-logger-in-a-library):
  configure handlers at the application boundary.

## Modernization refresh, 2026-11-02

Owning references record the contracts and unverified runtime checks:
[Python](../packages/backend/.apm/skills/kit-python-service/SKILL.md) (`TypeIs`
versus `TypeGuard`, typed decorators),
[Temporal](../packages/temporal/.apm/skills/kit-temporal/references/guide.md),
[identity](../packages/identity/.apm/skills/kit-identity/references/guide.md),
[client authentication](../packages/frontend/.apm/skills/kit-client-auth/references/guide.md),
[dependency auditing](dependency-security.md) and the
[runtime guard](../packages/shared/.apm/skills/kit-agent-runtime/references/guards.md).

## Agentic review and enforcement refresh, 2026-10-28

Conclusions are in the [development review](agentic-development-review.md).

- [Claude Code team code review](https://claude.dev/blog/solving-code-review-at-anthropic/):
  separate implementation, finding verification and human approval; vendor
  metrics are not toolkit guarantees.
- [Claude Code best practices](https://code.claude.com/docs/en/best-practices):
  executable outcomes and checkers over stronger wording or forced fan-out.
- [Claude review customization](https://code.claude.com/docs/en/code-review-customize),
  [Copilot instruction support](https://docs.github.com/en/copilot/reference/custom-instructions-support):
  discovery differs per surface; a file does not prove a service is active.
- [Claude hooks](https://code.claude.com/docs/en/hooks), [Copilot hooks](https://docs.github.com/en/copilot/reference/hooks-reference):
  verify event and failure contracts per host; session context must not provision.
- [GitHub rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets):
  whole-ruleset bypass and tag creation differ from approval exceptions and immutability.
- [Google engineering review](https://google.github.io/eng-practices/review/reviewer/looking-for.html):
  correctness, contracts and complexity over style preference.

## Cleanup revalidation, 2026-10-26

- [uv sync](https://docs.astral.sh/uv/concepts/projects/sync/), [uv CLI](https://docs.astral.sh/uv/reference/cli/):
  `--locked` prevents lock updates, not syncing; Task and CI use `--no-sync`
  after a separate `uv lock --check`.
- [math.isfinite](https://docs.python.org/3.13/library/math.html#math.isfinite),
  [sysconfig](https://docs.python.org/3.13/library/sysconfig.html),
  [reserved paths](https://docs.python.org/3.13/library/pathlib.html#pathlib.PurePath.is_reserved):
  adapter runtime contracts.
- Link-check replacements: [starlette.dev](https://starlette.dev/),
  [uvicorn.dev](https://uvicorn.dev/), [Postman schemas](https://schema.postman.com/).
- [detect-secrets inline allowlisting](https://github.com/Yelp/detect-secrets/tree/v1.5.0#inline-allowlisting):
  synthetic findings carry inline allowlist annotations instead of baseline or
  filter changes.

## Prompt and structure grounding, 2026-10-26

- [VS Code prompt files](https://code.visualstudio.com/docs/agent-customization/prompt-files):
  manually invoked entry points; Local scope is not a guarantee for other hosts.
- [PEP 8](https://peps.python.org/pep-0008/) and its
  [naming section](https://peps.python.org/pep-0008/#package-and-module-names):
  project consistency first; no one-class-per-file rule.
- [PyPA layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/):
  import isolation is separate from folder depth.
- [functools 3.13](https://docs.python.org/3.13/library/functools.html),
  [Placeholder 3.14](https://docs.python.org/3.14/library/functools.html#functools.Placeholder),
  [inspect.signature](https://docs.python.org/3.13/library/inspect.html#inspect.signature):
  `Placeholder` is not available on the 3.13 minimum.
- [CommonMark fenced code](https://spec.commonmark.org/0.31.2/#fenced-code-blocks):
  code-fence examples are not links; the shared link extractor ignores fences.

## Behavior and standards refresh, 2026-10-24

Fetched independently of a private local comparison; nothing was copied.

| Source | Constraint applied |
| --- | --- |
| [Agent Skills](https://agentskills.io/specification.md), [VS Code skills](https://code.visualstudio.com/docs/agent-customization/agent-skills), [Claude skills](https://code.claude.com/docs/en/skills) | Portable metadata subset; resources load on demand |
| [VS Code agents](https://code.visualstudio.com/docs/agent-customization/custom-agents), [Claude subagents](https://code.claude.com/docs/en/sub-agents), [Claude permissions](https://code.claude.com/docs/en/permissions) | Tool access needs host evidence; workers are not sandboxes |
| [Context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents) | Just-in-time retrieval, compact handoffs |
| [Langfuse versions](https://langfuse.com/docs/prompt-management/features/prompt-version-control), [datasets](https://langfuse.com/docs/evaluation/experiments/datasets) | Versions differ from labels; missing labels fail |
| [Hydra](https://github.com/hydra-ecosystem/hydra), [multirun](https://hydra.cc/docs/tutorials/basic/running_your_app/multi-run/), [instantiation](https://hydra.cc/docs/advanced/instantiate_objects/overview/) | Bound calls and cost; reject untrusted targets; 1.4 is a release candidate |
| [DSPy Predict](https://dspy.ai/current/api/modules/Predict/), [MIPROv2](https://dspy.ai/current/api/optimizers/MIPROv2/), [saving](https://dspy.ai/current/tutorials/saving/) | Input-only candidate; reject untrusted executable serialization |
| [Trivy images](https://raw.githubusercontent.com/aquasecurity/trivy/main/docs/guide/target/container_image.md), [filtering](https://raw.githubusercontent.com/aquasecurity/trivy/main/docs/guide/configuration/filtering.md), [databases](https://raw.githubusercontent.com/aquasecurity/trivy/main/docs/guide/configuration/db.md) | Scan the immutable built image; rendered docs returned HTTP 403, so repository docs were used |
| [OpenSSF OSPS 2026-08-28](https://baseline.openssf.org/versions/2026-08-28-checklist.md), [SLSA 1.2](https://slsa.dev/spec/v1.2/) | Local templates establish no maturity or SLSA level |

## Resource-depth refresh, 2026-10-19

| Source | Constraint applied |
| --- | --- |
| [Agent Skills specification](https://agentskills.io/specification) | Metadata, procedure and resources are separate context levels |
| [VS Code skills](https://code.visualstudio.com/docs/agent-customization/agent-skills) | Repository and personal layers coexist; selection does not isolate |
| [VS Code MCP](https://code.visualstudio.com/docs/agent-customization/mcp-servers) | Local servers can execute code; review trust, auth and tools |
| [Claude settings](https://code.claude.com/docs/en/settings), [hooks](https://code.claude.com/docs/en/hooks) | Multiple permission scopes; hooks run with user permissions |

Endpoints for all 11 integrations are linked from the
[integration procedure](../packages/shared/.apm/skills/kit-editor/references/mcp.md);
`REVIEWED_*` placeholders stand in for consumer approval.

For the current per-skill resource census, run
`uv run --locked python -m scripts.checks.resources --json`.

## Primary sources

APM and agent hosts:
[quickstart](https://microsoft.github.io/apm/quickstart/),
[releases](https://github.com/microsoft/apm/releases),
[policy](https://microsoft.github.io/apm/enterprise/policy-reference/),
[lockfile](https://microsoft.github.io/apm/reference/lockfile-spec/),
[manifest](https://microsoft.github.io/apm/reference/manifest-schema/) (virtual
packages use `owner/repo/path#ref`),
[audit](https://microsoft.github.io/apm/reference/cli/audit/),
[0.39.4 policy discovery](https://github.com/microsoft/apm/blob/v0.39.4/src/apm_cli/policy/discovery.py),
[VS Code instructions](https://code.visualstudio.com/docs/agent-customization/custom-instructions),
[Claude memory](https://code.claude.com/docs/en/memory),
[Agent Plugins](https://agent-plugins.org/),
[Copier configuration](https://copier.readthedocs.io/en/stable/configuring/),
[Langfuse experiments](https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk),
[Ruff preview policy](https://docs.astral.sh/ruff/preview/).

GitHub governance:
[CODEOWNERS](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners),
[dependency graph](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependency-graph),
[dependency review](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependency-review),
[dependency review action 5.0.0](https://github.com/actions/dependency-review-action/releases/tag/v5.0.0),
[private vulnerability reporting](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/configure-vulnerability-reporting/configure-for-a-repository),
[Actions hardening](https://docs.github.com/en/actions/reference/security/secure-use),
[reusable workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows),
[artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations),
[gh release create](https://cli.github.com/manual/gh_release_create),
[generated release notes](https://docs.github.com/en/repositories/releasing-projects-on-github/automatically-generated-release-notes),
[actionlint 1.7.12](https://github.com/rhysd/actionlint/releases/tag/v1.7.12),
[Scorecard action 2.4.4](https://github.com/ossf/scorecard-action/releases/tag/v2.4.4),
[Codecov YAML](https://docs.codecov.com/docs/codecov-yaml),
[Codecov status](https://docs.codecov.com/docs/commit-status),
[CodeRabbit configuration](https://docs.coderabbit.ai/configuration/file),
[CodeRabbit file selection](https://docs.coderabbit.ai/pr-reviews/which-files),
[CodeRabbit reference](https://docs.coderabbit.ai/reference/configuration).

Python data libraries and markup:
[Pydantic models](https://pydantic.dev/docs/validation/latest/concepts/models/),
[fields](https://pydantic.dev/docs/validation/latest/concepts/fields/),
[validators](https://pydantic.dev/docs/validation/latest/concepts/validators/),
[serialization](https://pydantic.dev/docs/validation/latest/concepts/serialization/),
[v2 migration](https://pydantic.dev/docs/validation/latest/get-started/migration/),
[settings](https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/),
[Polars 2.0](https://pola.rs/posts/release-polars-2/),
[upgrade guide](https://docs.pola.rs/releases/upgrade/2/),
[lazy API](https://docs.pola.rs/user-guide/lazy/using/),
[lazy schemas](https://docs.pola.rs/user-guide/lazy/schemas/),
[Python UDFs](https://docs.pola.rs/user-guide/expressions/user-defined-python-functions/),
[Polars on PyPI](https://pypi.org/project/polars/),
[Sphinx inline markup](https://www.sphinx-doc.org/en/master/usage/restructuredtext/basics.html#inline-markup),
[Docutils literals](https://docutils.sourceforge.io/docs/user/rst/quickref.html#inline-markup),
[CommonMark code spans](https://spec.commonmark.org/0.31.2/#code-spans).

## Revalidation

Update this record when changing APM, native runtimes, metadata, policy or
installation ownership. Released source outranks newer unreleased documentation.
