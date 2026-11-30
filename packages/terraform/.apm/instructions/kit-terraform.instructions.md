---
description: Apply to Terraform configuration for Azure, variables, and module declarations.
applyTo: "**/*.tf,**/*.tfvars,**/*.tfvars.json"
---

# Terraform

- Preserve backend and state ownership; never move, import, or mutate state implicitly.
- Use a remote backend with locking and encryption; never commit state files, plan files, or the `.terraform/`
  directory.
- Commit `.terraform.lock.hcl` and constrain `required_version` using the repository's policy.
- Type every variable, add `validation` blocks for ranges and formats, and mark secrets `sensitive = true` without
  committing values.
- Mark sensitive outputs, and avoid exposing secrets through outputs at all where possible.
- Prefer `for_each` with stable keys over `count` for collections so reordering does not recreate resources.
- Use `moved` blocks for refactors instead of manual state edits.
- Review `lifecycle` settings such as `prevent_destroy` and `ignore_changes`, and imported resources.
- Keep reusable modules small with explicit inputs and outputs, and no provider configuration inside them.
- Run format, validate, and the configured linters before an approved plan.
- Keep plans and state files out of source control and shared logs.
- Target Azure with `azurerm`, adding `azapi` only where `azurerm` lacks coverage; store state in the `azurerm`
  backend with `use_azuread_auth = true` and its blob lease locking.
- Exception: the delivery infra modules are `azapi`-only by design so their ARM bodies match the Bicep twins; keep
  that, as the Container Apps module `REFERENCE.md` explains.
- Use the `kit-terraform-validation` skill for validation steps.
