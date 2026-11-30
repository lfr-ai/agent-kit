# Azure providers, credentials, and modules

Azure is the supported cloud for this skill. Terraform reaches Azure through
the `azurerm` provider, falls back to `azapi` where `azurerm` lacks coverage,
and can consume Azure Verified Modules (AVM). Versions and support facts were
checked in 2026-11.

## Provider choice and pinning

| Provider or module | Source | Latest checked | Suggested constraint | Use for |
| --- | --- | --- | --- | --- |
| AzureRM | `hashicorp/azurerm` | 5.14.0 | `~> 5.5` (the blueprint uses `public_network_access`, added in 5.5.0) | Default for every resource it supports |
| AzAPI | `Azure/azapi` | 2.14.0 | `~> 2.0` | Resource types, API versions, or properties AzureRM does not expose yet |
| Azure Verified Modules | `Azure/avm-res-<provider>-<type>/azurerm` | varies | exact `version = "x.y.z"` | Reviewed compositions of one resource with its secure defaults |

- Start with AzureRM. Add AzAPI only for a gap, and record the gap next to
  the resource:
  - `azapi_update_resource` sets a property AzureRM does not expose on a
    resource AzureRM still manages.
  - `azapi_resource` manages a resource type or preview API version that
    AzureRM does not support. Its `type` pins `<resource-type>@<api-version>`;
    keep `schema_validation_enabled` at its default `true`.
  - `azapi_resource_action` runs an operation (for example, a POST action)
    instead of managing a resource.
- When AzureRM gains support, migrate the AzAPI resource with `aztfmigrate`
  and review the plan for replacements.
- Constrain each provider to one major version and let the committed
  `.terraform.lock.hcl` fix the exact build. Upgrade one major at a time, read
  the upgrade guide, and review the plan for replacements caused by changed
  defaults. AzureRM 5.0, for example, stopped registering resource providers
  by default and made `allow_nested_items_to_be_public` default to `false`.
- AVM modules are mostly pre-1.0, so pin exact versions and read the release
  notes for every bump. They collect usage telemetry unless the consumer sets
  `enable_telemetry = false`; record that decision.
- Provider configuration lives only in root modules; modules declare
  `required_providers` and, for aliases, `configuration_aliases`.

## Provider configuration

```hcl
provider "azurerm" {
  features {
    key_vault {
      purge_soft_delete_on_destroy = false
    }
  }

  storage_use_azuread = true
}
```

- `features {}` is required, even when empty. Its defaults decide destroy
  behavior: `prevent_deletion_if_contains_resources` defaults to `true`,
  while Key Vault, App Configuration, API Management, and Cognitive Services
  default to purging soft-deleted objects on destroy. Set
  `purge_soft_delete_on_destroy = false` where recovery matters; do not restate
  defaults.
- `storage_use_azuread = true` makes the provider reach the Blob and Queue
  APIs with Entra ID instead of shared keys, which is required once
  `shared_access_key_enabled = false`.
- `resource_provider_registrations` defaults to `none` from 5.0. Register the
  required resource providers out of band (or list them in
  `resource_providers_to_register`) so the plan identity does not need
  subscription-level register rights.
- The subscription comes from `ARM_SUBSCRIPTION_ID` or `subscription_id`;
  AzureRM requires one since 4.0. Set it per environment so a mis-scoped
  identity fails before planning.

The [providers template](../assets/blueprint/providers.tf.template) applies
these settings.

## Credentials in CI

Use OpenID Connect workload identity federation; never store client secrets
or storage account keys as repository secrets. Workflow mechanics
(environments, approvals, subject claims) belong to `kit-delivery-pipelines`;
the review only checks that the plan identity is read-scoped.

| Setting | Read by | Value |
| --- | --- | --- |
| `ARM_USE_OIDC` | AzureRM, AzAPI, `azurerm` backend | `true` |
| `ARM_CLIENT_ID` | AzureRM, AzAPI, `azurerm` backend | App registration or user-assigned identity client ID |
| `ARM_TENANT_ID` | AzureRM, AzAPI, `azurerm` backend | Entra tenant ID |
| `ARM_SUBSCRIPTION_ID` | AzureRM, AzAPI | Target subscription |
| `use_azuread_auth` | `azurerm` backend | `true` in `backend.hcl` (or `ARM_USE_AZUREAD=true`) |

- GitHub Actions jobs that request the token need `id-token: write`. The
  `azure/login` action is needed only when the job also runs the Azure CLI.
- Plan identity: read-only, with `Reader` on the target scope plus
  `Storage Blob Data Reader` on the state container. It cannot take the
  state lease, so plans run with `-lock=false` and never write state.
- Apply identity: a separate identity with write roles on the target
  resource groups only plus `Storage Blob Data Contributor` on the state
  container for the lease, bound to a protected environment.
- The [plan workflow](../assets/blueprint/github/terraform-plan.yml.template)
  shows the variables and permissions; pull requests plan dev only and prod
  is planned only from `main`.

## TFLint ruleset

The [TFLint template](../assets/blueprint/.tflint.hcl.template) pins the
`azurerm` ruleset (latest checked release 0.33.0) next to the bundled
`terraform` ruleset. It checks AzureRM argument values such as names, SKUs,
and sizes. There is no AzAPI ruleset; AzAPI validates `type` and `body`
against its embedded schemas while `schema_validation_enabled` stays `true`.
Run `tflint --init` in CI to download the pinned plugin.

## Review checklist

- [ ] AzureRM and AzAPI are each constrained to one major version; the lock
      file is committed.
- [ ] Every AzAPI resource names the AzureRM gap it fills and pins an API
      version.
- [ ] AVM modules are pinned to exact versions, with a telemetry decision.
- [ ] The `features` block keeps the resource group deletion guard and makes
      purge-on-destroy explicit for soft-delete services that hold data.
- [ ] `storage_use_azuread = true` and storage shared keys are disabled.
- [ ] CI uses OIDC; plan and apply identities differ; no client secrets.
- [ ] Resource providers are registered out of band.
- [ ] The TFLint `azurerm` ruleset is enabled and pinned.

## Sources

- <https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs>
- <https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/guides/features-block>
- <https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/guides/5.0-upgrade-guide>
- <https://registry.terraform.io/providers/hashicorp/azurerm/latest/docs/guides/service_principal_oidc>
- <https://registry.terraform.io/providers/Azure/azapi/latest/docs>
- <https://learn.microsoft.com/azure/developer/terraform/provider-selection-azurerm-vs-azapi>
- <https://learn.microsoft.com/azure/developer/terraform/overview-azapi-provider>
- <https://learn.microsoft.com/azure/developer/terraform/authenticate-to-azure>
- <https://learn.microsoft.com/azure/azure-resource-manager/management/resource-providers-and-types>
- <https://azure.github.io/Azure-Verified-Modules/indexes/terraform/tf-resource-modules/>
- <https://developer.hashicorp.com/terraform/language/backend/azurerm>
- <https://developer.hashicorp.com/terraform/language/files/dependency-lock>
- <https://github.com/terraform-linters/tflint-ruleset-azurerm>
- <https://docs.github.com/en/actions/security-for-github-actions/security-hardening-your-deployments/configuring-openid-connect-in-azure>
