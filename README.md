# Agent Kit

[![CI](https://github.com/lfr-ai/agent-kit/actions/workflows/toolkit-ci.yml/badge.svg)](https://github.com/lfr-ai/agent-kit/actions/workflows/toolkit-ci.yml)
[![CodeQL](https://github.com/lfr-ai/agent-kit/actions/workflows/security-codeql.yml/badge.svg)](https://github.com/lfr-ai/agent-kit/actions/workflows/security-codeql.yml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/lfr-ai/agent-kit/badge)](https://securityscorecards.dev/viewer/?uri=github.com/lfr-ai/agent-kit)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Reusable, opt-in guidance for AI coding agents—distributed as pinned
[APM](https://github.com/microsoft/apm) packages for GitHub Copilot and Claude
Code.

**Consumers install a named profile with APM. They do not need an Agent Kit
Python package or `agent-kit` command.** The `apm` command below is Microsoft's
APM installer.

## Why use it?

- Start with one stack-specific profile instead of a large, always-on prompt.
- Keep reusable guidance in one reviewed source and pin the packages you use.
- Ship procedures alongside templates and runnable checks—not just advice.

The source checkout supports validation and disposable APM smoke tests.
See [compatibility](docs/compatibility.md) for the delivery contracts and the
limits of that evidence.

## Install a profile in your project

These steps are for a **consumer repository**—the application or service where
you want to use the guidance. You need Git and the
[APM CLI](https://github.com/microsoft/apm#installation); this repository pins
APM CLI 0.39.4. You do not need its Python/Bun toolchain.
Remote installation requires a reviewed release tag that contains the profile
and its package dependencies. The [consumer walkthrough](docs/setup-completeness.md#2-choose-a-profile-in-the-consumer-repository)
covers the manifest, local policy, installation, compilation, audit, and frozen
CI replay. Use the [contributor workflow](#contributing) to exercise delivery
from a source checkout.

## Choose a profile

| Profile | Includes | Good starting point for |
| --- | --- | --- |
| `shared` | Shared guidance | Any repository, without a specific stack |
| `backend` | `shared` + `backend` | Python services, APIs, persistence and packaging |
| `frontend` | `shared` + `frontend` | React and TypeScript clients |
| `fullstack` | `shared` + `backend` + `frontend` + `coordination` | Applications maintained across client and server |
| `iac` | `shared` + `iac` | Infrastructure, containers and delivery |
| `terraform` | `shared` + `iac` + `terraform` | Terraform on Azure |
| `bicep` | `shared` + `iac` + `bicep` | Bicep and ARM on Azure |
| `remote-access` | `shared` + `iac` + `remote-access` | SSH, bastion and remote access |
| `workflows` | `shared` + `workflows` | Specification, audit and simplification workflows |
| `ai` | `shared` + `backend` + `ai` | Retrieval, model clients and AI evaluation |
| `temporal` | `shared` + `backend` + `temporal` | Durable workflows and replay-safe tests |
| `identity` | `shared` + `identity` | Entra ID, OIDC, scopes and roles |

Use one profile for the common case. Add another package only when you
intentionally need an independent capability set; profile selection does not
isolate you from guidance or tools already supplied by your agent host.

### Beyond profiles

Three packages are source for other deliverables, not APM bundles:

| Package | What it is |
| --- | --- |
| [`packages/delivery`](packages/delivery/README.md) | Reusable CI checks, GitHub and Azure DevOps pipelines, and Azure Bicep/Terraform modules. |
| [`packages/runtime`](packages/runtime/README.md) | `platform-kit-runtime`: a typed FastAPI library with its own wheel and import name (`platform_kit_runtime`), so it does not take the `agent-kit` prefix. |
| [`packages/starter`](packages/starter/README.md) | Copier template that renders an Azure-ready service from the two packages above. |

The [package index](packages/README.md) describes every package in this repository.

## Two repositories, two responsibilities

### Agent Kit source repository

This repository is where maintainers edit reusable source under
`packages/*/.apm/` and define profile membership in [`catalog.json`](catalog.json).
The catalog records inheritance, budgets and validation rules. It is not read by
APM at install time.

The generated profile meta-packages contain manifests rather than copies of
the portable capabilities. A single `backend` reference selects `shared`,
`backend`, and the native role packages for the requested targets. The
separate [profile reference](.agents/agentic-setup/profiles.md) explains
selection, generation, and ownership.

Maintainers use repository tasks—not a consumer-facing Agent Kit CLI:

```powershell
task profiles:build
task verify -- source
task apm:smoke
```

### Consumer repository

The consumer owns its root `apm.yml`, `apm.lock.yaml`, policy, application
checks, project facts, private knowledge, and secrets. APM installs the
selected profile into that repository's agent-tool locations. The lock records
the resolved revisions and integrity data.

## What profiles deliver—and what they do not

Profiles deliver selected instructions, skills, prompts, hooks, declared MCP
configuration, and target-specific native roles. Each profile declares its MCP
configuration directly, so consumers can keep transitive MCP trust disabled.
A profile is not a sandbox or a replacement for host permissions, application
tests, or security review. Disposable smoke tests cover local dependency
resolution, not remote release resolution or live IDE and model behavior.

## Documentation

| Topic | Guide |
| --- | --- |
| Step-by-step consumer adoption | [Setup walkthrough](docs/setup-completeness.md) |
| Consumer templates and package references | [Consumer templates](docs/consumer-templates.md) |
| Package and MCP trust | [APM policy](docs/policy.md), [MCP adoption](docs/mcp-adoption.md) |
| Compatibility limits | [Compatibility](docs/compatibility.md) |
| Capability evaluation cases and observation limits | [Evaluation instructions](tests/evals/README.md) |
| Profile source and generated packages | [Profile reference](.agents/agentic-setup/profiles.md) |
| Packages in this repository | [Package index](packages/README.md) |
| Contributing and governance | [Contributing](CONTRIBUTING.md), [governance](GOVERNANCE.md) |
| Maintainer commands | [PROJECT.md](PROJECT.md) |

## Contributing

For work on **this repository**, install the prerequisites in
[Contributing](CONTRIBUTING.md), then run:

```powershell
task bootstrap
task verify
task apm:smoke
```

Bootstrap installs locked development tools and Git hooks; on Windows it also
registers the checkout path in your user environment. It is not a consumer
installation step. See [developer tooling](docs/devtools.md) for focused checks.

Read [CONTRIBUTING.md](CONTRIBUTING.md), [GOVERNANCE.md](GOVERNANCE.md) and
[SUPPORT.md](SUPPORT.md). Report vulnerabilities through [SECURITY.md](SECURITY.md).
Found incorrect reusable guidance? Follow the
[improvement loop](docs/feedback.md); include a small synthetic reproduction,
not private project code.

## License

[MIT](LICENSE). Dependencies and referenced sources keep their own licenses.
