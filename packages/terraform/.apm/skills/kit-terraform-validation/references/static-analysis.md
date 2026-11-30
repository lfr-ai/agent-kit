# Static analysis pipeline

Run cheap, offline checks first and stop at the first failing stage. None of
these stages needs cloud credentials.

| Order | Command | Catches |
| --- | --- | --- |
| 1 | `terraform fmt -check -recursive -diff` | Formatting drift |
| 2 | `terraform init -backend=false` then `terraform validate` | Syntax, references, provider schema errors |
| 3 | `terraform test` (root and each module) | Broken contracts and validation rules |
| 4 | `tflint --init` then `tflint --recursive` | Deprecated syntax, invalid instance types, naming, unused declarations |
| 5 | `trivy config .` or `checkov -d .` | Insecure settings (public access, missing encryption, weak TLS) |
| 6 | `terraform-docs . --output-check` | Stale module documentation |

## TFLint

- The bundled `terraform` ruleset runs its `recommended` preset without a
  plugin block; pin the `azurerm` ruleset to a reviewed release. It flags
  invalid AzureRM names, SKUs, and sizes before a plan reaches Azure. AzAPI
  resources have no TFLint ruleset; rely on AzAPI schema validation and the
  plan.
- `call_module_type` defaults to `"local"`, which inspects local child
  modules; `"all"` also inspects downloaded registry modules.
- Silence a rule inline only with a reason:
  `# tflint-ignore: terraform_unused_declarations # kept for module consumers`.

## Trivy and Checkov

- Choose one configuration scanner, not both by default. The Trivy template
  selects only Terraform misconfiguration scanning; keep repository credential
  checks in the existing secret scanner. Hadolint and zizmor cover other targets
  and do not replace Terraform security analysis.
- Use `trivy config --config infra/trivy.yaml infra` from the repository
  root: Trivy resolves `misconfiguration.terraform.vars` paths from its
  working directory, not the scan target, and the plan workflow's Trivy step
  runs at the root. The `config` subcommand forces
  misconfiguration scanning, so repeating `scan.scanners` is unnecessary.
  `misconfiguration.scanners: [terraform]`, the HIGH/CRITICAL filter and
  `exit-code: 1` remain deliberate overrides. Skipping `.terraform` and
  excluding downloaded-module findings are different scopes; retain both.
  This configuration is not a general-purpose `trivy image` configuration.
- Both scan HCL for misconfigurations; both can also scan a plan JSON, which
  resolves variables and module outputs that static HCL scanning cannot see.
  Their Azure checks target AzureRM resources such as storage, Key Vault, and
  networking; confirm a scanner understands any AzAPI resource before relying
  on it, and review AzAPI `body` settings by hand.
- Fail on HIGH and CRITICAL; record accepted findings in an ignore file
  (`.trivyignore`, or `#checkov:skip=CKV_...:reason` comments) with an owner
  and expiry. Never lower the severity threshold to pass a build.
- Scan plan JSON only where the runner is trusted, because it contains
  sensitive values.

## terraform-docs

Generate module READMEs from source so inputs, outputs, and provider
requirements cannot drift from documentation. Use injection mode between
`BEGIN_TF_DOCS` and `END_TF_DOCS` markers and run with `--output-check` in CI.

## Pre-commit integration

Run stages 1, 2, 4, and 6 in pre-commit for fast feedback; keep tests and
security scans in CI where tool versions are pinned.

## Review checklist

- [ ] All six stages run in CI with pinned tool versions.
- [ ] Linter and scanner suppressions carry a reason, owner, and expiry.
- [ ] Module READMEs are generated, not hand-edited.

Templates: [.tflint.hcl](../assets/blueprint/.tflint.hcl.template),
[trivy.yaml](../assets/blueprint/trivy.yaml.template),
[.terraform-docs.yml](../assets/blueprint/.terraform-docs.yml.template),
[plan workflow](../assets/blueprint/github/terraform-plan.yml.template).

## Sources

- <https://developer.hashicorp.com/terraform/cli/commands/fmt>
- <https://developer.hashicorp.com/terraform/cli/commands/validate>
- <https://github.com/terraform-linters/tflint/blob/master/docs/user-guide/config.md>
- <https://github.com/terraform-linters/tflint-ruleset-azurerm/blob/master/docs/README.md>
- <https://trivy.dev/docs/latest/guide/coverage/iac/terraform/>
- <https://github.com/aquasecurity/trivy-checks/tree/main/checks/cloud/azure>
- [Trivy v0.69.1 config subcommand](https://github.com/aquasecurity/trivy/blob/v0.69.1/pkg/commands/app.go)
- [Trivy v0.69.1 misconfiguration options](https://github.com/aquasecurity/trivy/blob/v0.69.1/pkg/flag/misconf_flags.go)
- <https://www.checkov.io/7.Scan%20Examples/Terraform%20Plan%20Scanning.html>
- <https://terraform-docs.io/user-guide/configuration/>
