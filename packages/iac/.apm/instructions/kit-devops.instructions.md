---
description: Apply to deployment scripts and environment definitions.
applyTo: "**/*.azcli,**/deploy/**/*.sh,**/deploy/**/*.ps1,**/deploy/**/*.yml,**/deploy/**/*.yaml,**/deployment/**/*.sh,**/deployment/**/*.ps1,**/deployment/**/*.yml,**/deployment/**/*.yaml,**/environments/**/*.yml,**/environments/**/*.yaml"
---

# Deployment and environments

- Build once and deploy the same immutable artifact (an image digest, not a tag) to every environment; vary behavior
  only through configuration.
- Parameterize deploy scripts per environment and refuse to run when the target environment or a required parameter is
  missing.
- Make deploys idempotent; inspect current state before changing it and support a preview or dry run.
- Keep secrets in Azure Key Vault or GitHub and Azure DevOps environment secrets, never in scripts, parameter files, or
  command lines.
- Run deploy automation with managed or workload identities and least privilege, never personal credentials.
- Pin the CLI, image, and tool versions that deploy scripts use.
- Define health checks and a rollback path (previous artifact or traffic switch) before rollout; prefer staged or
  blue-green rollouts.
- Never expose admin or metrics endpoints publicly; proxy configuration follows the edge-networking instructions.
- Keep environment configuration in version control and document every environment-specific value.
- Do not run deploy, rollout, or production commands from an authoring session.
- Use the `kit-infra-review` skill for deployment review and the `kit-delivery-pipelines` skill for promotion,
  rollout, and rollback design.
