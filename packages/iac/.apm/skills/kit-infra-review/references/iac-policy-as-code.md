# Policy as code for Azure

Place controls at three points. A rule that must never be broken belongs at
the Azure Policy boundary, because source and preview checks can be skipped.
Positioning only: this reference helps choose tools; it does not configure
them. Versions checked 2026-10.

| Point | Purpose | Fails | Bypassed by |
| --- | --- | --- | --- |
| Before merge (source) | Fast feedback on code | The pull request | Anyone applying outside CI |
| On the preview (plan JSON, what-if) | Evaluate resolved values and module output | The pipeline before apply | Local applies with write access |
| Azure Policy boundary (Azure Resource Manager) | Enforce on every API call, any tool | The Azure Resource Manager request | Only policy administrators or exemptions |

## Before merge

| Tool | Scope | Notes |
| --- | --- | --- |
| TFLint with the AzureRM ruleset | Terraform HCL | `tflint-ruleset-azurerm` (0.33.0) catches invalid SKUs, locations, and deprecated arguments; pin the plugin version. |
| Trivy (`trivy config`) | Terraform, plan JSON, ARM, Dockerfile | tfsec is now part of Trivy; prefer Trivy for new work. |
| Checkov | Terraform (AzureRM), ARM, Bicep, Dockerfile | Graph-based checks across resource relationships; custom checks in Python or YAML. |
| PSRule for Azure | Bicep, ARM templates, and parameter files | More than 500 rules aligned to the Azure Well-Architected Framework; expands templates before testing. |
| Bicep linter | Bicep | Configure rule levels in `bicepconfig.json`; see `kit-azure-validation`. |

Choose one general misconfiguration scanner (Trivy or Checkov) per
repository to avoid duplicate, conflicting suppressions. Every suppression
carries a reason, an owner, and an expiry.

## On the preview

| Tool | Input | Positioning |
| --- | --- | --- |
| OPA with Conftest | `terraform show -json` output or ARM JSON | Rego rules (`deny`, `warn`, `violation`) for organization-specific checks such as allowed locations, required tags, or forbidden resource types. |
| Trivy or Checkov on plan JSON | Terraform plan JSON | Resolves variables and module outputs that HCL scanning cannot see. Plan JSON holds sensitive values; scan it only on trusted runners. |
| Terraform Policy | `terraform plan -policies` | Generally available in Terraform 1.17 for `plan`, `apply`, and `query`. |
| Sentinel and OPA policy sets | HCP Terraform and Terraform Enterprise runs | Enforced between plan and apply inside the hosted service, with enforcement levels from advisory to mandatory. Only applies when runs execute there. |
| What-if review | `az deployment group what-if` output | The Bicep and ARM preview; `kit-azure-validation` reviews it for destructive and scope changes. |

## Azure Policy boundary

| Scope | Preventive | Detective and remediation |
| --- | --- | --- |
| Management group or subscription | Azure Policy with `deny` effects, assigned at management group scope; deployment stack deny settings | Azure Policy `audit`, `modify`, and `deployIfNotExists` with remediation tasks |

Azure Policy stops a change regardless of which IaC tool, the portal, or a
script made it, so it is the only layer that protects against an operator
with direct Azure access.

## Choosing rules for each layer

1. Write the rule once in plain language with an owner, for example
   "storage must not allow public access".
2. Enforce it with Azure Policy if a built-in or custom definition can.
3. Mirror it before merge so authors learn early, using the scanner's built-in
   check where one exists.
4. Add a preview-time rule only for what static scanning cannot see:
   computed values, cross-module relationships, and counts of destructive
   actions (the plan reviewer in `kit-terraform-validation` already fails on
   deletes and replacements).
5. Test policies like code: a passing and a failing fixture per rule.

## Review checklist

- [ ] Each must-never rule is enforced by an Azure Policy assignment.
- [ ] One general scanner per repository, pinned, with expiring suppressions.
- [ ] The AzureRM TFLint ruleset and PSRule for Azure are pinned.
- [ ] Preview-time policy runs on trusted runners against the exact plan.
- [ ] Every custom policy has a passing and a failing test fixture.

## Sources

- <https://github.com/terraform-linters/tflint-ruleset-azurerm>
- <https://trivy.dev/docs/latest/guide/coverage/iac/>
- <https://github.com/aquasecurity/tfsec>
- <https://www.checkov.io/1.Welcome/What%20is%20Checkov.html>
- <https://azure.github.io/PSRule.Rules.Azure/>
- <https://www.conftest.dev/>
- <https://www.openpolicyagent.org/docs/latest/>
- <https://developer.hashicorp.com/terraform/policy>
- <https://developer.hashicorp.com/terraform/cloud-docs/policy-enforcement>
- <https://learn.microsoft.com/azure/governance/policy/overview>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/deployment-stacks>
- <https://learn.microsoft.com/azure/azure-resource-manager/bicep/deploy-what-if>
