# IaC decision guide

Azure is the only supported cloud. Choose between Bicep and Terraform with
the AzureRM and AzAPI providers on the same criteria, and rule out options
that fail a hard constraint. Product facts were verified in 2026-10 and
release numbers re-checked in 2026-11 against the sources listed at the end;
re-check release and licensing pages before a decision depends on them.

## Current landscape (verified 2026-10)

| Tool | Latest release checked | License | Azure coverage | State or history |
| --- | --- | --- | --- | --- |
| Bicep / ARM | Bicep 0.49.2 | MIT (Bicep) | Every resource type and API version, on release | Azure deployment history; deployment stacks |
| Terraform | 1.17.2 | BUSL-1.1 (since 1.6) | Through the providers below | `azurerm` backend in Azure Storage, or HCP Terraform |
| AzureRM provider | 5.14.0 | MPL-2.0 | Curated subset; new features often lag | Terraform state |
| AzAPI provider | 2.14.0 | MPL-2.0 | Any resource type and API version, including preview | Terraform state |

## Tool profiles

### Bicep and ARM templates

- Azure-native: no state file, because Azure Resource Manager is the source of
  truth. Preview with what-if. Day-zero support for new Azure resource types
  and API versions.
- Deployment stacks manage a set of resources as one unit, can delete or
  detach resources removed from the template, and can apply deny settings
  that block changes outside the stack.
- Azure Verified Modules publish maintained Bicep modules in the public
  registry. Choose Bicep when the team prefers no state management or the
  license policy rejects BUSL-1.1. Review with `kit-azure-validation`.

### Terraform

- HCL configuration, provider plugins from the Terraform Registry, a
  `.terraform.lock.hcl` dependency lock, and `terraform plan` as the preview.
- Licensed under the Business Source License 1.1 since 1.6. Internal use is
  generally permitted, but products that compete with HashiCorp offerings are
  restricted; have legal review the license text for your use, especially if
  you embed or host Terraform for others.
- Recent additions include ephemeral values (1.10), write-only arguments
  (1.11), `terraform query` with list resources and provider actions (1.14),
  and Terraform Policy with the `-policies` flag, generally available in 1.17.
- HCP Terraform and Terraform Enterprise add remote runs, private registry,
  Sentinel and OPA policy sets, and Stacks.
- Store state with the `azurerm` backend: one blob per root module in an
  Azure Storage account, Microsoft Entra ID authentication (workload identity
  federation from CI), native blob locking, and blob versioning for recovery.

### AzureRM and AzAPI providers

- AzureRM is the default: curated, typed resources with validation and broad
  module support (including Azure Verified Modules for Terraform).
- AzAPI is a thin layer over the Azure Resource Manager REST APIs: any
  resource type at any API version, including preview features, with full
  state fidelity and preflight validation.
- Use both in one configuration: `azapi_resource` for a service AzureRM does
  not support yet, `azapi_update_resource` for a property AzureRM does not
  expose, and `azapi_resource_action` for operations outside create, read,
  update, and delete. Move resources back to AzureRM with `aztfmigrate` once
  supported (see [migrations](iac-migrations.md)).

## Criteria

Score each candidate 0 (fails) to 3 (strong) on every row. A 0 on a hard
constraint eliminates the option.

| Criterion | Hard constraint? | Questions |
| --- | --- | --- |
| Azure coverage | Yes | Does it cover every Azure resource type, API version, and property in scope, including Microsoft Entra ID and DNS? |
| Support status | Yes | Is the tool supported and released within the last year? |
| Licensing | Yes | Does the license meet company policy for internal use, embedding, and hosting? |
| Preview | Yes | Is there a reviewable preview (plan or what-if) produced in CI? |
| Team skills | No | Which languages and tools does the owning team already maintain? |
| State ownership | No | Who stores state, who can read it, how is it locked, backed up, and encrypted? |
| Policy integration | No | Which policy engines can evaluate source, preview, and the Azure Policy boundary? |
| Ecosystem | No | Are maintained modules available (for example Azure Verified Modules)? |
| Drift | No | Is drift reported, corrected, or invisible until the next change? |
| New-feature latency | No | How quickly are new Azure resource types and API versions supported? |
| Operating cost | No | Hosted service fees, runner time, and the effort to upgrade versions. |
| Exit cost | No | How hard is it to leave: state conversion, import, or rewrite? |

## Typical outcomes

| Situation | Usual choice |
| --- | --- |
| No wish to manage state, or day-zero Azure features needed | Bicep with deployment stacks |
| Platform landing zone with deny settings against out-of-band change | Bicep deployment stacks |
| License policy rejects BUSL-1.1 | Bicep |
| Team already operates Terraform, or one plan must also cover Microsoft Entra ID and GitHub | Terraform with AzureRM |
| A resource type, API version, or property is missing from AzureRM | AzAPI for that resource, beside AzureRM |
| Dozens of root modules with shared backend and provider blocks | Shared modules and a CI matrix; consider HCP Terraform Stacks |

Record the decision with the [decision record](../assets/templates/iac-decision-record.md.template)
and the [tool matrix](../assets/templates/iac-tool-matrix.md.template).

## Sources

- <https://learn.microsoft.com/azure/developer/terraform/comparing-terraform-and-bicep>
- <https://learn.microsoft.com/azure/developer/terraform/provider-selection-azurerm-vs-azapi>
- <https://learn.microsoft.com/azure/developer/terraform/overview-azapi-provider>
- <https://learn.microsoft.com/azure/developer/terraform/store-state-in-azure-storage>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/overview>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/deployment-stacks>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/deploy-what-if>
- <https://azure.github.io/Azure-Verified-Modules/>
- <https://github.com/Azure/bicep/releases>
- <https://github.com/hashicorp/terraform/releases>
- <https://github.com/hashicorp/terraform/blob/main/LICENSE>
- <https://github.com/hashicorp/terraform-provider-azurerm/releases>
- <https://github.com/Azure/terraform-provider-azapi/releases>
- <https://developer.hashicorp.com/terraform/language/backend/azurerm>
- <https://developer.hashicorp.com/terraform/language/stacks>
- <https://developer.hashicorp.com/terraform/policy>
