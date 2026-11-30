# State, backends, locking, and refactoring blocks

## State is sensitive

Terraform state records every managed attribute, including values marked
`sensitive` and secrets returned by providers (connection strings, keys,
generated passwords). Treat state with the same controls as the secrets in it.

- Store state in the `azurerm` backend: an Azure Storage blob encrypted at
  rest, protected by blob versioning and soft delete, and readable only by
  the identities that plan and apply.
- Separate state per environment (distinct storage account, and ideally a
  distinct subscription) so a dev identity cannot read or lock production
  state.
- Prefer `ephemeral` variables and write-only arguments (Terraform 1.10+ and
  1.11+) for secrets that should never be persisted in state or plan files.

## The azurerm backend and locking

| Setting | Source | Purpose |
| --- | --- | --- |
| `use_azuread_auth = true` | `backend.hcl` or `ARM_USE_AZUREAD` | Entra ID data-plane access; no storage account keys |
| `storage_account_name`, `container_name`, `key` | `backend.hcl` per environment | Locate the state blob |
| `use_oidc`, `client_id`, `tenant_id` | `ARM_USE_OIDC`, `ARM_CLIENT_ID`, `ARM_TENANT_ID` in CI | OIDC workload identity federation |
| `lookup_blob_endpoint`, `resource_group_name`, `subscription_id` | `backend.hcl` | Needed only to look up Azure DNS zone endpoints from the management plane |

- Locking is native: the backend takes a lease on the state blob. Every
  identity that writes state (apply, import, state commands) therefore needs
  `Storage Blob Data Contributor` on the state container, the recommended
  least-privilege data-plane role; read-only data access cannot lock.
- Use partial configuration: an empty `backend "azurerm" {}` block plus
  `-backend-config=environments/<env>/backend.hcl`. The file holds identifiers
  only; credentials come from the environment (OIDC in CI, `az login`
  locally).
- Never disable locking (`-lock=false`) for an operation that writes state.
  Use `-lock-timeout=5m` so concurrent applies wait instead of failing. The
  one exception is a CI plan by a read-only identity
  (`Storage Blob Data Reader`): it cannot take the lease, so it runs with
  `-lock=false`; it never persists state, and apply rejects a saved plan made
  stale by a concurrent write.
- `terraform force-unlock` is an operator action taken only after confirming
  the holding run is dead; record the lock ID and reason.

## State storage account hardening

- Disable shared key access and anonymous blob access, and require TLS 1.2,
  as the [storage module](../assets/blueprint/modules/storage/main.tf.template)
  does for workload accounts.
- Enable blob versioning plus blob and container soft delete so an
  overwritten or deleted state blob can be restored.
- Restrict network access with a private endpoint or the storage firewall;
  CI runners then need a network path to the account.
- Azure Storage encrypts data at rest by default; add a customer-managed key
  only when policy requires it, and keep the key recoverable.
- Grant data-plane roles on the container, not the account or subscription,
  and keep production state in a separate account and subscription.

## Workspaces versus directories

CLI workspaces share one configuration and one backend with separate state
files. They suit short-lived copies of the same environment. For long-lived
environments with different access controls, use separate backend
configurations (one key per environment, as in the blueprint) so permissions
can differ per environment.

## Refactoring without replacement

Renaming a resource address in configuration looks like destroy-and-create
unless Terraform is told the objects are the same.

- `moved { from = ... to = ... }` records a rename or a move into or out of a
  module. Keep the block for as long as any state might still hold the old
  address; for shared modules, keep it across at least one major version.
- `import { to = ... id = ... }` adopts an existing object (1.5+). Pair it with
  `terraform plan -generate-config-out=generated.tf` to draft configuration,
  then edit the result. The plan must report the import with no unintended
  changes.
- `removed { from = ... lifecycle { destroy = false } }` stops managing an
  object without deleting it (1.7+).
- Prefer these blocks over `terraform state mv`, `state rm`, and
  `terraform import` commands: blocks are reviewed in pull requests and
  previewed by `plan`, while state commands mutate remote state immediately.

## Review checklist

- [ ] Backend is `azurerm` with `use_azuread_auth = true`, blob versioning,
      soft delete, and restricted network access.
- [ ] Apply identities hold `Storage Blob Data Contributor` and read-only
      plan identities `Storage Blob Data Reader` on the state container only;
      no storage account keys are used.
- [ ] Each environment has its own state and access boundary.
- [ ] No credentials in backend files or variables.
- [ ] Renames use `moved`; adoptions use `import`; detachments use `removed`.
- [ ] Plan shows moves, imports, and forgets with zero unexpected changes.

Templates: [versions.tf](../assets/blueprint/versions.tf.template),
[dev backend](../assets/blueprint/environments/dev/backend.hcl.template),
[prod backend](../assets/blueprint/environments/prod/backend.hcl.template),
[moved.tf](../assets/blueprint/moved.tf.template). Provider credentials and
plan identities: [Azure providers](azure-providers.md).

## Sources

- <https://developer.hashicorp.com/terraform/language/state/sensitive-data>
- <https://developer.hashicorp.com/terraform/language/backend>
- <https://developer.hashicorp.com/terraform/language/backend/azurerm>
- <https://developer.hashicorp.com/terraform/language/state/locking>
- <https://learn.microsoft.com/azure/developer/terraform/store-state-in-azure-storage>
- <https://learn.microsoft.com/azure/storage/blobs/versioning-overview>
- <https://learn.microsoft.com/azure/storage/blobs/soft-delete-blob-overview>
- <https://learn.microsoft.com/azure/storage/common/storage-private-endpoints>
- <https://learn.microsoft.com/azure/role-based-access-control/built-in-roles/storage#storage-blob-data-contributor>
- <https://learn.microsoft.com/azure/role-based-access-control/built-in-roles/storage#storage-blob-data-reader>
- <https://developer.hashicorp.com/terraform/cli/commands/plan>
- <https://developer.hashicorp.com/terraform/language/modules/develop/refactoring>
- <https://developer.hashicorp.com/terraform/language/import>
- <https://developer.hashicorp.com/terraform/language/resources/syntax#removing-resources>
- <https://developer.hashicorp.com/terraform/language/values/variables#exclude-values-from-state>
