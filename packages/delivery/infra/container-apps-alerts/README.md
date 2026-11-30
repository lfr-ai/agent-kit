# Azure Container Apps alerts (opt-in)

Five focused metric alerts for an **existing** Container App: replica restarts,
HTTP 5xx responses, sustained CPU and memory pressure, and slow responses.
Prefer a caller-owned Azure Monitor action group with
Teams and optionally email receivers; email-only can create a group here.
Choose **one** canonical implementation:
[Bicep](bicep/main.bicep) **or** [Terraform](terraform/main.tf), never both
over the same resources.

Vendor this directory from a reviewed immutable revision, retaining the delivery
package's MIT license/provenance. Reference `bicep/main.bicep` as a
resource-group-scoped module or `terraform` as a local Terraform child module.
The caller owns the resource group, the Container App, the Teams workflow,
provider authentication and state.

## What is included

| Part | Reason |
| --- | --- |
| Action group | Reuse an existing group by ID, or create one with email receivers. No Teams webhook secret enters this stack. |
| Restart alert | A replica restarted more than 3 times (`RestartCount` maximum): crash loop or failing probes. |
| 5xx alert | More than 5 HTTP 5xx responses in 5 minutes (`Requests`, `statusCodeCategory` = `5xx`). Needs ingress. |
| CPU alert | Average `CpuPercentage` above 85 % of the app's CPU limit for 15 minutes. |
| Memory alert | Average `MemoryPercentage` above 85 % of the app's memory limit for 15 minutes. |
| Latency alert | Average `ResponseTime` above 2000 ms for 15 minutes, severity 3 (Informational). Needs ingress. |
| Input guards | Exactly one of email receivers, an existing group ID, or explicit dev/test-only `unmonitored=true`. Invalid or conflicting destinations fail. Thresholds are range-checked. |

Restart and 5xx alerts evaluate every minute over 5 minutes; CPU, memory and
latency evaluate every 5 minutes over 15 minutes so short spikes stay quiet.
All are severity 2 (Warning) except latency, and all resolve themselves when
the signal clears.

**Why five.** Each rule maps to one distinct user-facing failure: crashing,
erroring, saturated CPU, memory exhaustion, or slow. Fewer would miss one of
those; more (per-status-code, replica-count or log-query rules) would mostly
duplicate them and train people to ignore notifications. A "no replicas" alert
is deliberately not included; [REFERENCE.md](REFERENCE.md) explains when to add
one.

**Why universal defaults work.** `CpuPercentage` and `MemoryPercentage` are
relative to the app's own configured limits, so 85 % means the same for every
size (unlike absolute `UsageNanoCores`/`WorkingSetBytes`). The CPU, memory and
`ResponseTime` metrics are still **preview** in Azure Monitor; if Microsoft
changes them, these rules need review. Tune any threshold without forking:

| Bicep / Terraform input | Default | Allowed |
| --- | --- | --- |
| `restartThreshold` / `restart_threshold` | 3 | 0–100 |
| `serverErrorThreshold` / `server_error_threshold` | 5 | 0–10000 |
| `cpuThresholdPercent` / `cpu_threshold_percent` | 85 | 1–99 |
| `memoryThresholdPercent` / `memory_threshold_percent` | 85 | 1–99 |
| `latencyThresholdMs` / `latency_threshold_ms` | 2000 | 1–60000 |

Windows, frequencies and severities are fixed module policy.

## Inputs

Bicep uses camelCase; Terraform uses the corresponding snake_case.

| Required | Meaning |
| --- | --- |
| `namePrefix` | 2–32 lowercase letters/digits/single hyphens; start with letter, end alphanumeric. The first 12 characters become the action group short name. |
| `stage` | `dev`, `test`, `staging`, `prod`; separate prefixes/groups/state per stage |
| `containerAppResourceId` | ARM ID of the existing app, canonical casing (`/subscriptions/…/resourceGroups/…/providers/Microsoft.App/containerApps/…`) |
| `resource_group_id` | Terraform only: existing resource group ARM ID for the alert resources |

Supply `emailReceivers` (empty list by default), or
`existingActionGroupResourceId` (omitted, null, by default; an empty string is
rejected). Supplying the
existing group ID creates **only the five alerts**: no action group resource,
data-source read, receiver configuration or webhook URL enters this stack.
The operator configures and tests email, Teams, Logic Apps or other receivers in
that existing group. Inline receivers and an existing group ID are mutually
exclusive. This is the preferred path for a workflow that uploads preview files.

`unmonitored` defaults to false. Set it explicitly only for dev/test without
notifications. This standalone module then creates the five rules with empty
actions and no group. The starter's `alertsUnmonitored` /
`alerts_unmonitored` passes straight through to this input, so its dev and test
rules also exist but notify nobody. Teams
workflow authorization, connections and co-owners stay in the operator's setup.

| Stage | Receivers | Alert rules |
| --- | --- | --- |
| `dev`, `test` | Email or existing group, or explicit `unmonitored=true` | Five metric rules; empty actions only with opt-out |
| `staging`, `prod` | Email or existing group with operator-verified receivers; opt-out rejected | Five metric rules |

Output: the action group ID, or null with `unmonitored=true`.
An existing group is not imported, modified or deleted by this module.

The [Azure bootstrap](../../docs/bootstrap.md) grants Reader only, which is
**insufficient** to create alerts or action groups. The operator grants scoped
alert-write and referenced-resource access separately.

## Verify and adopt

From the repository root using installed tools:

```powershell
uv run --locked pytest tests\integration\delivery\infra\test_container_apps_alerts.py -q
```

The tests use the installed pinned Bicep/Terraform toolchain and the
**Azure/azapi 2.13.0** baseline. Full Terraform validation reuses
the `CONTAINER_APPS_AZAPI_MIRROR` provider mirror. Missing tools or providers
are skips, not live validation.

Before adoption, rollback is removal of these sources and their test. After
adoption, notifications already sent, alert history and the Teams workflow are
not undone by a source revert. Reverting to the two-rule revision makes
Terraform plan deletion of the CPU, memory and latency rules; incremental Bicep
leaves them behind for explicit operator cleanup.
Terraform includes a `moved` block from `azapi_resource.notify` to
`azapi_resource.notify[0]`, preserving the owned group's identity when the new
input stays omitted. Switching an already deployed stack to an existing group is
an ownership change: Terraform plans removal of its old owned group; Bicep
incremental deployment leaves it behind. Review that transition rather than
assuming the same ID automatically transfers ownership.
The legacy inline webhook input and the speculative Resource Health rule were
removed. Existing pinned consumers keep their old implementation until a reviewed
upgrade. Terraform will plan removal of the old health rule; incremental Bicep
leaves it behind for explicit operator cleanup. Before upgrading an inline Teams
group, move receiver ownership deliberately; do not let an apply silently remove
the only working destination.
See [operator gates, Teams setup, rollback and sources](REFERENCE.md).
