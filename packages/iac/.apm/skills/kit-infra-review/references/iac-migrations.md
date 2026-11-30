# IaC migrations

Every migration follows the same safety rule: one owner per resource at all
times. The old tool loses write access only after the new tool shows a
no-change preview for the same resources. Facts checked 2026-10.

## Common phases

1. **Freeze.** Stop applies from the old tool for the resources in scope;
   announce the window and disable scheduled runs.
2. **Back up.** Copy the Terraform state (or export the deployment stack
   template and resource list) and enable blob versioning on the state
   storage account. Record checksums.
3. **Adopt.** Bring resources under the new tool with import blocks, a state
   conversion tool, or a native import operation. Never recreate a stateful
   resource to adopt it.
4. **Prove.** The new tool's preview must show no create, delete, or replace
   for adopted resources. Small in-place updates (tags, defaults) need a
   written decision.
5. **Cut over.** Remove the old tool's write permissions, archive its state,
   and switch CI. Keep the backup until the first successful apply.
6. **Roll back** if the preview cannot reach zero changes: restore the
   backup, return write access to the old owner, and record why.

## ARM JSON to Bicep

Follow the five Bicep migration phases: convert, migrate, refactor, test,
and deploy.

1. **Convert.** Export the template (or use the existing JSON) and run
   `az bicep decompile --file main.json`. Decompilation is best effort; the
   output is a draft, not a deployable file.
2. **Migrate.** Create a new Bicep file and copy each resource across,
   fixing names, API versions, and hard-coded values flagged by the
   `decompiler-cleanup` linter rule.
3. **Refactor.** Split modules, add parameter decorators, and prefer Azure
   Verified Modules where they fit.
4. **Test.** Run `az deployment group what-if` against a test environment;
   expect no change for resources that already exist.
5. **Deploy.** Run what-if against production with production parameters,
   then deploy, preferably as a deployment stack.

## Terraform and Bicep on Azure

Coexistence rule: a resource is owned by Terraform or by Bicep, never both.

- Divide by layer or by resource group: for example the platform team's Bicep
  deployment stacks own the landing zone, and workload Terraform reads its
  outputs with data sources.
- Bicep or ARM to Terraform: use Azure Export for Terraform (`aztfexport`) to
  generate HCL and state for a resource, resource group, or query result, or
  write `import` blocks and run `terraform plan -generate-config-out=generated.tf`.
  Treat generated code as a draft: replace literals with variables, remove
  read-only properties, and split it into modules. Delete the deployment stack
  with `--action-on-unmanage detachAll` before Terraform takes over, so the
  resources stay in place.
- Terraform to Bicep: remove resources from Terraform with
  `removed { from = ... lifecycle { destroy = false } }`, then deploy Bicep
  that declares the same resources and confirm what-if reports no change.

## AzureRM and AzAPI

- `aztfmigrate` moves `azurerm_*` resources to `azapi_resource` and back. It
  rewrites HCL and state without recreating Azure resources; run
  `terraform plan` afterwards and expect no changes.
- Move a resource to AzAPI when it needs a preview API version or a property
  AzureRM does not expose yet; move it back once AzureRM supports it fully.
- An `azapi_resource` import ID includes the API version as a query
  parameter (`<resource-id>?api-version=<version>`).

## Import tools

- Terraform `import` blocks (1.5 and later; `for_each` from 1.7) are the
  reviewed path. `terraform query` with list resources (1.14 and later) can
  discover existing objects and generate import configuration where the
  AzureRM provider supports it.
- `aztfexport` exports a resource, a resource group, or an Azure Resource
  Graph query result to AzureRM or AzAPI configuration and state; the Azure
  portal offers the same export for many resource types.
- Bicep has no state to import into: declare the existing resource and
  confirm what-if reports no change, or reference it with the `existing`
  keyword when another owner manages it.

## Migration plan checklist

- [ ] Scope lists every resource, its current owner, and its new owner.
- [ ] State and templates are backed up with checksums; versioning is on.
- [ ] Adoption uses import or state conversion, never recreate-and-copy.
- [ ] The new tool's preview reports zero create, delete, or replace.
- [ ] The old tool's write access is removed on a recorded date.
- [ ] Rollback steps were rehearsed on a non-production boundary.

## Sources

- <https://developer.hashicorp.com/terraform/language/import>
- <https://developer.hashicorp.com/terraform/language/import/generating-configuration>
- <https://developer.hashicorp.com/terraform/language/resources/syntax#removing-resources>
- <https://learn.microsoft.com/azure/developer/terraform/azure-export-for-terraform/export-terraform-overview>
- <https://learn.microsoft.com/azure/developer/terraform/how-to-migrate-between-azurerm-and-azapi>
- <https://learn.microsoft.com/azure/developer/terraform/overview-azapi-provider>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/migrate>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/decompile>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/deployment-stacks>
