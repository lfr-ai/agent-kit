# Packages

Every directory here is one package. Consumers do not install capability
bundles one by one: they install a generated profile from
[`profiles/`](../profiles), which pins the bundles that
[`catalog.json`](../catalog.json) selects. See
[choose a profile](../README.md#choose-a-profile).

## APM capability bundles

Each bundle is an APM package named `agent-kit-<directory>`.

Every catalog profile includes `shared`, which owns the
[question and decision policy](shared/.apm/skills/kit-agent-runtime/references/user-interaction.md)
for all bundles. Workers escalate questions to the main conversation; automatic
"user unavailable" replies never count as a decision or approval. Delegation and
parallel execution of independent workers are decided by the coordinator, never
asked. Consumers
update their pinned profile through APM to receive source changes. The portable
editor template is opt-in, not automatically merged into consumer settings.

| Package | Description |
| --- | --- |
| [`shared`](shared/apm.yml) | Core agent guidance for planning, testing, documentation, security and verification. |
| [`backend`](backend/apm.yml) | Python backend guidance for FastAPI and Django services, typing, persistence, APIs, caching and packaging. |
| [`frontend`](frontend/apm.yml) | Frontend guidance for typed React clients, accessibility, design systems, forms and browser tests. |
| [`coordination`](coordination/apm.yml) | Fullstack guidance for coordinating client and server changes and shared naming. |
| [`iac`](iac/apm.yml) | Infrastructure guidance for read-only IaC, CI, container, networking and observability review. |
| [`terraform`](terraform/apm.yml) | Terraform on Azure guidance (azurerm, azapi) for authoring and plan review. |
| [`bicep`](bicep/apm.yml) | Bicep guidance for Azure authoring and what-if review. |
| [`remote-access`](remote-access/apm.yml) | Remote-access guidance for SSH, bastion hosts and server automation review. |
| [`workflows`](workflows/apm.yml) | Workflow guidance for specifications, codebase audits, graph analysis and simplification reviews. |
| [`ai`](ai/apm.yml) | AI guidance for agent systems, model clients, retrieval, evaluation, queues and streaming. |
| [`temporal`](temporal/apm.yml) | Temporal guidance for durable workflows, activities, replay-safe tests and operations. |
| [`identity`](identity/apm.yml) | Identity guidance for Microsoft Entra, OAuth 2.1/OIDC, access control and frontend authentication. |

## Other packages

These are not APM bundles and are not part of any profile.

| Package | Kind | Description |
| --- | --- | --- |
| [`delivery`](delivery/README.md) | Delivery assets | Reusable CI checks, GitHub and Azure DevOps pipelines, and Azure Bicep/Terraform modules. |
| [`runtime`](runtime/README.md) | Python library | `platform-kit-runtime`: a typed FastAPI foundation with health routes, RFC 9457 errors and opt-in extras. |
| [`starter`](starter/README.md) | Copier template | Renders APM onboarding and an optional FastAPI or Django service from the root [`copier.yml`](../copier.yml). |

Package ownership is summarized in [OWNERSHIP.md](../OWNERSHIP.md).
