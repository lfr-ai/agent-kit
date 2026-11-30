# Azure targets: identity, registries, and progressive delivery

Verified as of 2026-10-27 against the GitHub and Microsoft Learn documentation
listed under Sources; Functions and Static Web Apps rows rechecked 2026-11.
Action versions in the templates were the latest major releases on that date
(`azure/login` v3); pin each to a reviewed full commit SHA.

Azure is the supported cloud. The pipeline shape is the same for every Azure
target: CI builds and attests one digest, CD verifies it, deploys
`name@sha256:...` to each environment through an environment-scoped OIDC
identity, shifts traffic in steps, smoke checks, and rolls back by traffic
switch. Only the traffic-shifting primitive differs per hosting service.

## OIDC federation with Microsoft Entra

GitHub issues a short-lived OIDC token to jobs with `id-token: write`. The
`sub` claim of a job that names an environment is
`repo:<owner>/<repo>:environment:<name>`; repositories created after
2026-07-15 (or renamed or transferred after it, or opted in) emit
`repo:<owner>@<owner-id>/<repo>@<repo-id>:environment:<name>`. Pin that
subject per environment; never trust the whole issuer.

| Trust object | Pin | Workflow step |
| --- | --- | --- |
| federated identity credential on an Entra application or user-assigned managed identity (at most 20 per identity) | issuer `https://token.actions.githubusercontent.com`, exact `subject`, audience `api://AzureADTokenExchange`; no wildcards | `azure/login` with `client-id`, `tenant-id`, `subscription-id` |

- Give each environment its own identity and credential, with role
  assignments scoped to that environment's resource group.
- Never store a client secret or the `creds` JSON (`AZURE_CREDENTIALS`) for
  deployment; the delivery checker reports `long-lived-credential` for it.
- See `environments-and-approvals.md` for the full setup.

The delivery checker's `oidc-permission` rule recognizes `azure/login` (and
any extra `--login-action`) and reports a deploy job that uses it without
`id-token: write`.

## Registries and promotion by digest

| Registry | Image reference by digest | Pull identity for the runtime | Hardening |
| --- | --- | --- | --- |
| GitHub Container Registry | `ghcr.io/<owner>/<image>@sha256:...` | registry credential on the platform or a public image | attestations can be pushed next to the image |
| Azure Container Registry | `<registry>.azurecr.io/<image>@sha256:...` | managed identity with `AcrPull` | lock released images; retention excludes rollback digests |

Rules that hold for every target:

- CI pushes to the registry the runtime pulls from (or imports by digest);
  copying an image between registries keeps the digest only when the
  manifest is copied unchanged, so verify the digest after any copy.
- CD resolves a lookup tag (for example `sha-<commit>`) at most once, then
  passes the digest; `gh attestation verify oci://<image>@sha256:...` needs
  registry credentials on the runner (`docker login` or `az acr login`).

## Progressive delivery primitives per Azure target

| Target | Primitive | Traffic control | Rollback | Template |
| --- | --- | --- | --- | --- |
| Azure Container Apps | revisions in multiple revision mode, labels (`<app>---<label>` URL) | revision weights summing to 100 | weight back to the previous revision kept active at 0% | `cd-container-apps.yml.template` |
| Azure App Service | staging slot plus swap with warm-up (`WEBSITE_SWAP_WARMUP_PING_PATH`) | optional percentage routing to a slot (`az webapp traffic-routing set`) | swap again | `cd-app-service-slots.yml.template` |
| Azure Functions (Premium, Dedicated, Consumption) | deployment slots (Consumption: one staging slot; Premium: 3; Dedicated: plan limit) | slot swap | swap again | adapt `cd-app-service-slots.yml.template` |
| Azure Functions (Flex Consumption) | no deployment slots; rolling updates site update strategy | instances drain onto the new version | redeploy the previous package | adapt; not templated |
| Azure Static Web Apps | pull request, branch, and named preview environments (`deployment_environment` input) | none; promotion deploys to production | redeploy the previous build | adapt; not templated |

Target-specific cautions:

- Container Apps: keep the previous revision active at 0% until the bake
  time ends; deactivating it removes the fast rollback.
- App Service and Functions slots: slot-specific (sticky) settings stay with
  the slot; percentage routing is sticky per client, so keep canary analysis
  on per-slot metrics, not request counts alone.
- Functions on Container Apps use Container Apps revisions, not slots.
- Static Web Apps pull request environments are created automatically only
  for GitHub Actions; preview environments have no custom domain and are not
  geo-distributed. Use password protection for unreleased content, store the
  deployment token as an environment secret, and reset it when it leaks.

## Choosing the target-specific template

Start from the Azure template closest to the hosting service, keep the shared
skeleton (resolve and verify, per-environment jobs with OIDC, smoke before and
after traffic, rollback on failure), and keep the infrastructure that defines
services, identities, and traffic policies in reviewed infrastructure code
(`kit-terraform-validation` or `kit-azure-validation`). Run
`check_delivery_workflow.py` on the result.

## Sources

- <https://docs.github.com/en/actions/reference/security/oidc>
- <https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-azure>
- <https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect>
- <https://learn.microsoft.com/en-us/entra/workload-id/workload-identity-federation-create-trust>
- <https://learn.microsoft.com/en-us/azure/container-apps/traffic-splitting>
- <https://learn.microsoft.com/en-us/azure/app-service/deploy-staging-slots>
- <https://learn.microsoft.com/azure/azure-functions/functions-deployment-slots>
- <https://learn.microsoft.com/azure/azure-functions/flex-consumption-site-updates>
- <https://learn.microsoft.com/azure/static-web-apps/preview-environments>
- <https://learn.microsoft.com/azure/static-web-apps/deployment-token-management>
- <https://learn.microsoft.com/azure/static-web-apps/password-protection>
