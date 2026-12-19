# Starter Azure deployment

The starter generates cloud sources only for `service=api`. `iac=bicep` or
`iac=terraform` generates the selected infrastructure and deployment path.
`iac=none` generates no infrastructure; by default it also emits no deploy
workflow. The opt-in `deployment_target=existing-container-app` instead emits
image and deployment workflows that update a platform-provisioned Container App
and ACR without generating or applying IaC. `service=none` never emits cloud
sources. Generation performs no fetch, installation, login, build or deployment.

## Existing platform-owned Container App

Choose `deployment_target=existing-container-app` only for an API that will
update an already-provisioned Azure Container App and Azure Container Registry.
This option requires `service=api`, `iac=none` and `registry=acr`. It emits no
`infra/`, vendor script, resource creation, identity, network, DNS or role
assignment. It only builds an image, pushes it to the existing ACR, and updates
the existing app's image to the exact build digest. The app must use
single-revision mode. The deployment does not configure the app's ingress,
environment, secrets, identity or registry pull settings.
The existing app's container port and runtime configuration must also match the
generated API image; this workflow does not migrate application settings.

The platform owner remains responsible for the app, ACR, networking, DNS,
runtime managed identity and its ACR pull authorization. The image-publishing
and deployment identities each need federation and separate, narrowly scoped
permissions; do not grant subscription-wide Owner merely to enable deployment.
Configure the app's runtime identity separately from both CI identities. ACR
using repository-permission ABAC requires the matching ABAC-aware registry
roles rather than legacy `AcrPush`/`AcrPull`.

For GitHub Actions, create protected environments named `dev`, `test`,
`staging` and `prod` as needed, and configure these environment variables:
`AZURE_IMAGE_CLIENT_ID`, `AZURE_DEPLOY_CLIENT_ID`, `AZURE_TENANT_ID`,
`AZURE_SUBSCRIPTION_ID`,
`AZURE_ACR_LOGIN_SERVER`, `AZURE_RESOURCE_GROUP`, `AZURE_CONTAINER_APP` and
`AZURE_HEALTH_URL` (an HTTPS readiness URL, checked after each update). Both
the image job and the deployment job use the environment, so required
reviewers approve each run twice. Configure
[GitHub OIDC federation](https://learn.microsoft.com/en-us/azure/developer/github/connect-from-azure-openid-connect)
for both environment identities and put deployment approvals on the environment.
Grant the image identity ACR push and app read access; grant
the deployment identity only the existing-app update permissions. The build
workflow validates settings and single-revision mode before publishing; the
pinned delivery workflow validates deployment inputs again before updating the
image.

For Azure Pipelines, create a protected variable group named
`<project>-<environment>` with `AZURE_ACR_LOGIN_SERVER`, `AZURE_RESOURCE_GROUP`,
`AZURE_CONTAINER_APP` and `AZURE_HEALTH_URL` (an HTTPS readiness URL). Create federated Azure Resource Manager service
connections `azure-image-<environment>` and `azure-deploy-<environment>` using
[Azure Pipelines workload identity federation](https://learn.microsoft.com/en-us/azure/devops/pipelines/library/connect-to-azure).
Authorize the image connection only for `image.yml` and the deploy connection
only for `deploy.yml`; scope their permissions to ACR push/app read and app
update respectively. To follow another naming standard, change the deploy
pipeline's `serviceConnection` pattern (default `azure-deploy-{environment}`,
for example `sc-billing-{environment}-deploy`) and the image pipeline's
`azureSubscription` together. Apply Required template checks only to the deploy
connection, because the image pipeline is inline. Use an agent pool with
private ACR/app network and DNS access when required; hosted runners cannot
reach private endpoints.

The deployment uses an immutable image digest, not a mutable tag. To roll back,
run the deploy workflow again with an earlier approved digest. This is an
image-only rollback, not an infrastructure, schema or application-data rollback.
No live Azure deployment is performed by generation or repository tests. The
single-revision requirement follows Microsoft's
[Container Apps revision guidance](https://learn.microsoft.com/en-us/azure/container-apps/revisions);
configure the runtime identity and registry permissions per
[managed identity image-pull guidance](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity-image-pull)
and the registry's
[RBAC/ABAC model](https://learn.microsoft.com/en-us/azure/container-registry/container-registry-rbac-abac-repository-permissions).

## Agent job workers

For FastAPI with `ai_jobs=true`, `iac=none` is required. The existing-app
workflow updates **only the API**. Operators provide the database, model
deployments, [reviewed migration](../runtime/docs/ai.md#resumable-jobs)
and a separate worker. No cloud resource is created by this option.

1. Run the approved API image by digest in a separate
   [Container Apps Job](https://learn.microsoft.com/en-us/azure/container-apps/jobs)
   with command `python -m app.agent_worker` instead of the HTTP server.
   Supply the generated settings and a dedicated managed identity with
   runtime database and inference access, not migration rights. Restrict
   start and execution overrides to trusted operators.
2. Start manually for a synthetic job, then use a UTC schedule or an
   external scheduler. Start with `parallelism=1`, `replicaCompletionCount=1`
   and a `replicaTimeout` allowing startup, up to 300 seconds of inference,
   checkpoint and shutdown. Each invocation attempts **one** step, not one
   entire job. Budget for backlog, interruptions and the job's absolute expiry.
   For a recurring schedule use `replicaRetryLimit=0`: the next scheduled
   invocation recovers expired leases. Do not multiply retries across layers.
3. Verify owner-only status, interruption and recovery, cancellation, review
   and a failed step before promotion. An exit code of zero can mean idle or
   more work queued. Monitor stored outcomes and queue age, not just exits.
   Compare review misses, completion, latency and cost with a direct baseline.
4. Canary new submissions on an isolated database or schema with matching
   workers. The checkpoint format version does not pin prompts, models or
   tools. Drain old work on compatible workers before removing them. Stop
   new submissions on regression and restore the previous producer. Jobs
   [do not support revisions](https://learn.microsoft.com/en-us/azure/container-apps/application-lifecycle-management):
   restore the saved worker digest and configuration for compatible jobs.
   Do not discard live leases, downgrade incompatible data or resubmit
   uncertain paid calls as new work.

The remaining infrastructure and deployment procedures below describe the
`iac=bicep` or `iac=terraform` path unless they explicitly say otherwise.

## Django services

`framework=django` deploys the same image and infrastructure, with these
differences:

- Bicep and Terraform default `APP_ALLOWED_HOSTS` to `[".azurecontainerapps.io"]`,
  because Container Apps ingress routes by host name. Replace it with your custom
  domain through the environment settings when you add one.
- Supply `APP_SECRET_KEY` as a Container Apps secret reference. It is required
  only once an installed app signs data (auth, messages or sessions), and the
  startup guard and `app.E001` system check validate that. Django refuses
  startup when those apps have no stable key. Run the full deployment checks
  with real production configuration; this guard does not execute every
  deployment check or prove a hosted workflow ran.
- Run `django-admin migrate` from the new image as a Container Apps job, with
  the migration identity that owns the schema (not the runtime identity, which
  has only table and sequence privileges), before traffic shifts. The app never
  migrates at startup, so replicas cannot race on schema changes.
- PostgreSQL readiness is not qualified for the 2-second platform
  probe timeout. Connection and default statement limits are each 5 seconds;
  identity, DNS and socket work can add time. Do not treat these as one request
  deadline or leave a migration's unlimited statement setting on a serving
  replica. Qualify transport cancellation and align the probe budget using
  real PostgreSQL and managed identity before production use.
- Entra token acquisition owns and closes a credential context for each new
  database connection. Offline tests do not certify live identity transport,
  database TLS or token retry latency.

The generated pipeline does not create or execute that migration job, serialize
migrations, or implement pre-traffic expand/migrate/contract orchestration.
Its single-revision deployment is not an automatic safe rollout for arbitrary
schema changes. Before adding business models, define the job, migration
identity, timeout, failure gate, backwards-compatible schema window and rollback
procedure. Static collection/serving also needs an explicit owner if Django
admin or staticfiles is selected. See the
[framework walkthrough](../../docs/framework-modernization.md#migration-and-rollback-walkthrough).

## Trust and ownership

Supply a reviewed, published `kit_commit`: exactly 40 lowercase hexadecimal
characters, not all zero. The same commit pins the reusable checks, deployment
workflow and Terraform module sources. Syntactic validation cannot establish
review or publication; the operator must confirm that the commit contains the
delivery modules, workflows and action closure before adopting it.
The commit must contain the environment-map, existing-workspace and action-group
interfaces described here; a module revision without them does not work with
the generated root. To adopt them, review a new full SHA and regenerate/re-vendor
from that exact checkout; never
copy dirty module files or replace the pin with a branch.

The generated stack has **dev, test, staging and prod** parameter files with an
explicit matching `stage`. Local remains cloud-independent Compose, never a cloud
dispatch choice. Caller-owned `infra/<stage>.bicepparam` or
`infra/<stage>.tfvars` supplies distinct names and, for Terraform, the target
resource group ID. The region defaults to that explicitly selected resource group;
no region or subscription is guessed. This is not production certification.
Replace every `REPLACE_` value; dispatch refuses unfinished parameters before
building an image. Keep resource names distinct from other stacks. Terraform and
Bicep are alternatives: never deploy both over the same resources without an
approved ownership/state migration.

The stack creates a user-assigned **runtime identity** (`<prefix>-identity`) and
an application **telemetry workspace** (`<prefix>-telemetry`), then the existing
delivery modules create:

- Container Apps environment and application, sending console/system logs to
  the stack-owned workspace; HTTPS-only ingress, port 8080, health probes and
  consumption capacity.
  Dev/test use public application ingress and zero-to-three replicas.
  **Staging is production-like:** staging and prod (`prodLike` in Bicep,
  `local.prod_like` in Terraform) use an **internal environment**, disabled
  public network access, zone redundancy, two-to-three replicas and deletion
  protection (a resource lock). App `ingress.external=true` means VNet clients can
  reach this internal environment, not that it is Internet reachable. Cost
  choices stay explicit per parameter file (for example `registrySku`,
  `registry_sku` and alert receivers); prod-like hardening is not a toggle.
  Shared data and AI modules still receive the real stage, so their own
  prod-only defaults (such as their locks) apply to prod only.
- With `telemetry=application-insights`, workspace-based Application Insights
  and a Monitoring Metrics Publisher role assignment to the runtime identity.
  The default `telemetry=none` omits Insights and its exporter wiring, not
  console diagnostics or platform alert rules.
- An optional email action group and restart, HTTP 5xx, CPU, memory and latency
  metric alerts, or those
  alerts referencing an existing caller-owned group (Teams, email or both).
  Staging and prod require a destination; dev/test can explicitly opt out.
- Selected PostgreSQL and/or text AI resources through their shared modules;
  `none` creates none of those resources. `ai=true` alone adds guidance only.

PostgreSQL is private in every cloud stage, including dev, so no broad firewall
exception is needed. Text AI uses an Entra-only public endpoint in dev and private
endpoints in test/staging/prod. A VNet exists only for those private resources or
the staging/prod internal app, so staging always needs a reviewed,
non-overlapping CIDR; supply one for other stages when needed.
Only selected private-service DNS zones are created, using network outputs
`appsSubnetResourceId`, `privateEndpointSubnetResourceId` and the
`postgresql`/`cognitiveServices`/`openai`/`aiServices` DNS keys (snake_case in
Terraform).

The internal staging/prod app has its default-domain private DNS zone and wildcard
and apex A records linked to its VNet. This is **not** the `containerApps`
Private Link zone: no redundant app private endpoint is created. The Container
Apps module's separate Private Link topology (`privateEndpoint`) remains
available to other callers.
Use reviewed VNet peering, DNS forwarding and runner placement for remote clients.
ACA supplies TLS termination and load balancing; no nginx or certificate service
is added.

**Azure Redis is not supported with Azure IaC:** the Entra integration has no
supported token-renewal/shutdown lifecycle. `cache=redis` with Azure IaC fails
generation explicitly; it neither provisions a cache nor falls back to keys.
Use `iac=none` for local Redis. No cloud-cache readiness is claimed.

The target resource group, PostgreSQL Entra administrator (when selected), and
any referenced action group must already exist. Owning the runtime identity
and telemetry workspace in the stack lets the Insights role assignment precede the
app without a dependency cycle. Deployment identity and runtime identity are
different principals. The deployment principal needs resource-group Contributor
and constrained authority for the Insights role assignment; do not grant
subscription-wide Owner merely to make deployment succeed. The separate
[Azure bootstrap](../delivery/docs/bootstrap.md) is offline by default and
operator-owned. Its `--access deploy` level grants exactly that pair: Contributor
plus a Role Based Access Control Administrator assignment constrained to a
reviewed role list (including Monitoring Metrics Publisher and Key Vault Secrets
User) for service principals. Its default `--access read` (Reader) is **not
sufficient** to deploy. Terraform state access is a separate, scoped grant.

With `telemetry=application-insights`, the stack supplies
`APPLICATIONINSIGHTS_CONNECTION_STRING` and `AZURE_CLIENT_ID`. The generated API
explicitly configures trace export, authenticating ingestion as the runtime
identity through `ManagedIdentityCredential`. It does not start a duplicate
FastAPI instrumentor or export SDK logs/metrics. Without an endpoint, local
startup does not load Azure telemetry or credentials. Console records carry
`trace_id` when a trace is active. Provisioning does not prove arrival: verify
actual spans and correlated logs in the deployed environment.

Each environment's stack shares its `<prefix>-telemetry` workspace between
console/system logs, optional Insights and selected service diagnostics. Its
diagnostic retention is 30 days; retention, access and resource protection
belong to the stack, not to the ACA module using it. Query console records in
`ContainerAppConsoleLogs_CL`; optional Insights operation IDs correlate with
console `trace_id`. Alert rules use platform metrics and do not depend on
Insights or workspace ingestion.

**Workspace consolidation is an operator change.** The standalone ACA
module defaults to its dedicated workspace; an explicitly supplied
existing workspace is never recreated or locked by that module. Before moving a
stack whose ACA environment has its own workspace onto the shared workspace:

1. Inventory both workspace IDs, resource/state addresses, diagnostic settings,
   Insights association, locks, RBAC, retention and all other consumers.
2. Keep the deployed composition until shared retention/access/residency is
   approved. Generate the consolidated revision separately and review the
   complete plan/what-if.
3. Preserve identities and use reviewed Terraform moved/import or ownership
   transitions. Do not simply remove an owned workspace from Terraform
   configuration: that can schedule deletion. Bicep incremental omission leaves
   it behind and does not transfer ownership.
4. Redirect ingestion only after the destination and permissions are ready.
   Historical data is not copied by changing a diagnostic destination.
5. Retain query access to the separate workspace for its retention and rollback
   obligations. Its eventual deletion is a separate operator decision.

Diagnostic retention is not an audit-retention or immutable-storage guarantee.

Structured console records persist centrally across container restarts within
the configured retention. Live streaming is not historical storage, and
collection is not guaranteed lossless. There is one sanitized access record per
request; a separate problem event adds failure attribution. SDK log export and
ingress HTTP logging are not enabled. Failures before application middleware have
no application access record. The five alerts use platform metrics independently
of log collection; see the [delivery test procedure](../delivery/infra/container-apps-alerts/REFERENCE.md).

## Bicep: offline, immutable vendoring

The generated `scripts/vendor_bicep.py` accepts an explicitly supplied toolkit
checkout whose `HEAD` equals `kit_commit`. It reads only `git cat-file` blobs at
that commit, never working-tree files, the index, a branch tip or an ambient
toolkit path. Dirty working-tree changes cannot enter the vendor output. Git lazy
fetch is disabled; absent objects fail without fetching.

Run in the generated consumer with an already installed Python and Git:

```powershell
python scripts/vendor_bicep.py --kit-checkout ..\agent-kit
python scripts/vendor_bicep.py --check
bicep format infra/main.bicep --stdout
bicep lint infra/main.bicep --no-restore
bicep build infra/main.bicep --no-restore --stdout
bicep build-params infra/dev.bicepparam --no-restore --stdout
```

Commit the entire resulting `infra/vendor/` tree, including `LICENSE`,
`PROVENANCE.md` and `manifest.json`. The manifest records the repository, commit,
source paths and SHA-256 of every blob. No ambient checkout is needed afterwards;
the root compiles after relocation. CI verifies the exact vendor inventory and
hashes before the reusable Bicep check. The manifest is a reviewed integrity
record, not an external signature: changing it together with the sources requires
a new source review. Reproduce from the reviewed checkout to verify authenticity.
Existing output is never overwritten; review a separately generated tree for an
upgrade. Do not copy uncommitted toolkit files into `vendor/`.

The workflow pins Bicep `0.49.2`. `using none` lets the parameter file omit the
image; the deployment workflow injects the built digest after compiling
parameters. This also means standalone parameter compilation is not full
parameter-to-template validation.

## Terraform: immutable modules, caller-owned state

The root accepts Terraform `~> 1.17.2` (the workstation install); CI and
deployment install exactly `1.17.2`. Azure DevOps verifies its SHA-256; GitHub
relies on the commit-pinned `hashicorp/setup-terraform` action. It pins AzAPI
`2.13.0` and all selected delivery modules with full-SHA Git URLs. It declares
an empty `azurerm` backend. No provider lock is
fabricated by Copier. An approved operator must initialize the generated root,
review and commit its platform-appropriate `.terraform.lock.hcl`, and provision
the state backend before dispatch. CI and deployment fail closed without the
lock. Provider bootstrap and module retrieval can use network; they are not part
of offline generation.
Follow the single [state-backend bootstrap procedure](../delivery/infra/terraform-state/README.md);
the identity bootstrap does not create backend storage.

With the required providers/modules already installed for this root:

```powershell
$env:CHECKPOINT_DISABLE = '1'
terraform -chdir=infra fmt -check -recursive -diff
terraform -chdir=infra validate -json
```

Do not claim provider validation from formatting or variable-only validation.
Do not run `init` as an offline check unless using an explicitly provisioned
mirror and module cache with network disabled.

The pinned deployment workflow owns initialization, preview, approval and
application of the saved plan. It uses Entra/OIDC backend access with separate
state keys `infra/dev.tfstate`, `infra/test.tfstate`, `infra/staging.tfstate` and
`infra/prod.tfstate`. State account/container are environment variables, not source
values. Never commit `.terraform/`, plans, state or credentials. Back up state
through the caller's approved process; changing IaC selection does not migrate it.

## GitHub setup and execution

The following steps cover the IaC deployment path. For
`deployment_target=existing-container-app`, use the platform-owned setup at the
start of this guide instead.

1. Review and commit application locks, parameters, vendor files or provider lock.
   The generated app's own `task ci` remains the application gate.
2. Create and protect each selected **dev/test/staging/prod** environment with required reviewers,
   *Prevent self-review*, cleared *Allow administrators to bypass configured protection rules*
   and deployment branches limited to *Protected branches only* or *Selected branches and
   tags* (reviewed `main`). This starter calls delivery with `protected: true`; the preflight
   fails, naming each missing setting, when protection cannot be verified.
   Availability of required reviewers depends on the repository's GitHub plan.
3. Configure environment variables `AZURE_DEPLOY_CLIENT_ID` (the deploy identity),
   `AZURE_IMAGE_CLIENT_ID` (the separate image identity, ACR push only),
   `AZURE_TENANT_ID` and
   `AZURE_SUBSCRIPTION_ID`; Terraform also needs `TFSTATE_STORAGE_ACCOUNT` and
   optionally `TFSTATE_CONTAINER` (default `tfstate`). Set up environment-scoped
   OIDC federation and least-privilege Azure roles out of band, or with
   [bootstrap](../delivery/docs/bootstrap.md#split-ci-identities-and-naming) run once
   with `--purpose deploy --access deploy` and once with `--purpose image`. Never
   reuse one identity for both. Staging and prod
   create `CanNotDelete` locks, which Contributor and the constrained RBAC
   administrator cannot write: before their first deploy, assign the lock-writer
   custom role from [deletion locks](../delivery/docs/bootstrap.md#deletion-locks).
4. For Bicep, set the **repository** variables `AZURE_RESOURCE_GROUP_DEV`,
   `AZURE_RESOURCE_GROUP_TEST`, `AZURE_RESOURCE_GROUP_STAGING` and
   `AZURE_RESOURCE_GROUP_PROD` for the environments you use. Each names its existing
   target group. A reusable-workflow call cannot read variables scoped
   to an environment that only the called job declares. The region defaults to
   that group.
   Optionally set the repository variable `AZURE_HEALTH_URL_<STAGE>` (for example
   `AZURE_HEALTH_URL_DEV`) to an HTTPS readiness URL such as
   `https://<host>/health/ready`; after the apply, delivery then requires a 2xx
   response, retrying briefly. Unset skips the check, and so does an ACR registry
   bootstrap, which deploys no app. Staging and prod are private,
   so their check needs a `runs-on` runner with VNet/DNS access.
5. Explicitly dispatch **Deploy environment** on reviewed `main`, choosing a cloud
   stage and a reviewed Linux runner label. Private data-plane checks and PostgreSQL
   bootstrap require VNet/DNS access; the exposed `runs-on` input passes through to
   the pinned reusable workflow. Checks run first; a
   read-only intent check also rejects unfinished parameters and a nonliteral or
   mismatching parameter stage. With `registry=acr` it reads the environment's
   registry name from the parameters; with `registry=ghcr` it requires the public
   image acknowledgement. Exactly one call to the Image workflow builds,
   pushes and attests the image for this deployment run. With GHCR, a separate job
   then verifies anonymous access to that exact manifest digest, without a stored login.
6. Only then does the pinned `delivery-azure-deploy.yml` receive the image output
   unchanged. It previews and applies the same compiled Bicep files or saved
   Terraform plan, behind its environment controls. There is no second
   apply engine in the starter.

PR CI has `contents: read` only, no environment and no OIDC or deployment
identity. Deployment has **no PR, push or workflow-run trigger**. With GHCR, the Image
workflow deliberately keeps its independent push/manual/call triggers;
therefore a push build and a later explicit dispatch can produce separate images,
but a deployment never substitutes that unrelated image for its own digest. With
ACR, the Image workflow is call-only.

## Image registry

The `registry` answer applies to `service=api` with Azure IaC or
`deployment_target=existing-container-app`.

**`acr` with Azure IaC (default).** Each environment's stack owns an Azure
Container Registry through the delivery `container-registry` module. Names come from
`registryName`/`registry_name` in each parameter file (5-50 lowercase letters and
digits, globally unique: change the generated value if it is taken), and
`registrySku`/`registry_sku` picks Basic or Standard for dev/test, and the
starter requires Premium for staging/prod because private endpoints need it (a
Premium dev/test registry would deny public pulls without a private endpoint, so
it is rejected too). Admin user and
anonymous pull are disabled. The runtime identity gets **AcrPull**, the separate
image identity named by `imagePushPrincipalId`/`image_push_principal_id` gets
**AcrPush** (the deploy identity never does), and the app pulls through
`registryServer` with that user-assigned identity; no registry password exists.
Staging/prod registries are private (private endpoint and `containerRegistry` DNS
zone) and use the module's prod stage, so they also get its lock and retention.

**`acr` with the existing target.** The platform team owns the existing ACR and
its configuration. The image workflow validates the login server and pushes a
digest-pinned image; it does not create the registry or alter registry
permissions. The platform must authorize the image identity to push and the
Container App's runtime identity to pull.

- The image job runs in the selected GitHub environment with `id-token: write`,
  logs in with `azure/login` (OIDC) and `az acr login`, pushes with Buildx,
  attaches BuildKit provenance/SBOM metadata and a GitHub digest attestation, and
  returns `<registry>.azurecr.io/<repo>@sha256:...`.
  The protected environment therefore asks for approval three times per run: the
  image job, the delivery preview (a `deployment: false` job in the same
  environment) and deploy, after the what-if or plan is visible; see
  [delivery approvals](../delivery/docs/deploy.md#approvals). A
  `registry-bootstrap` run skips the image job and asks twice.
- Staging/prod pushes need a runner with network access to the private registry:
  pass that runner label as `runs-on`.
- **Registry bootstrap.** The first deployment of an environment has no registry
  to push to. Dispatch once with `registry-bootstrap` set: the image job is
  skipped and the stack deploys the registry, network and shared resources
  without the app and alerts. Then dispatch again normally. Bicep never removes
  an existing app in incremental mode; the Terraform root refuses an empty image
  once `<prefix>` already has an app, so bootstrap cannot destroy it.
- Set `imagePushPrincipalId` (Bicep) or `image_push_principal_id` (Terraform) in
  each parameter file to the image identity's **principal (object) ID**, not its
  client ID. The default empty value grants no push, so the image job fails at
  `az acr login`/push until it is set. The deploy identity assigns AcrPush to
  that service principal; [bootstrap](../delivery/docs/bootstrap.md) `--access
  deploy` already allows AcrPush and AcrPull in its constrained role list. The
  image identity itself needs only `--purpose image` (Reader on the group).

**`ghcr`** keeps the public GHCR path and is for **dev or evaluation only**: the
image must be publicly readable, as described below. Do not use it for staging
or prod workloads that need private images.

## Azure DevOps setup and execution

With `ci=azure-devops`, no `.github/` directory is generated. Instead:

| File | Purpose |
| --- | --- |
| `.azuredevops/pipelines/ci.yml` | PR and main quality gate; extends `python-ci.yml` |
| `.azuredevops/pipelines/ci-web.yml` (React only) | Separate frozen-lock web gate; extends `bun-ci.yml` |
| `.azuredevops/pipelines/iac.yml` | For IaC selections: check-only Bicep or Terraform gate |
| `.azuredevops/pipelines/image.yml` | Manual build and push to the selected or existing environment's ACR; prints the digest |
| `.azuredevops/pipelines/deploy.yml` | IaC preview/deploy or, with the existing target, image-only update of the existing app |
| `.azuredevops/pipelines/renovate.yml` and `renovate.json` (`renovate=true` only) | Scheduled Renovate run; Python and web updates set auto-complete, which waits for the required build policies |

With `deployment_target=existing-container-app`, the generated `image.yml` and
`deploy.yml` are manual and main-only; `iac.yml` is not generated. Create a
variable group `<project>-<environment>` containing the ACR login server,
resource group, Container App name and HTTPS readiness URL.
Create federated service connections `azure-image-<environment>` and
`azure-deploy-<environment>`, and an Azure DevOps environment with approvals
and exclusive lock. Authorize the image connection only for `image.yml` and
the deploy connection only for `deploy.yml`; grant image push/app read and app
update permissions separately. Add Branch control to both connections and the
Required template check only to the deploy connection. The image pipeline
validates settings before Azure login, verifies the existing app is in
single-revision mode, and prints its exact digest. Dispatch `deploy.yml` on
`main` with that digest; the delivery template validates it and changes only
the existing app's image. Use a private-capable agent pool for private ACR,
app ingress, DNS or readiness checks, with Docker Buildx installed.

The following detailed setup steps describe the IaC deployment path; do not
apply its state-backend, registry-bootstrap or infrastructure permissions to
the existing-Container-App path.

For the IaC path, deployment pipelines reference the toolkit through repository
resource `delivery`, pinned with `ref: <kit_commit>`. Azure DevOps deployment
supports `registry=acr` only. The pinned commit must contain the `deployBranch`
and `pool` parameters of the selected Delivery template.

1. Create a GitHub service connection named `agent-kit-github` (or edit `endpoint`)
   and authorize it for these pipelines only.
2. Create two workload identity federation Azure Resource Manager service
   connections per environment, backed by two separate identities:
   `azure-deploy-<environment>` (the deploy identity, with the roles described
   above, authorized for `deploy.yml` only) and `azure-image-<environment>` (the
   image identity, whose AcrPush comes from `imagePushPrincipalId`/
   `image_push_principal_id`, authorized for `image.yml` only). To follow another
   naming standard, change the `serviceConnection` pattern in `deploy.yml` (for
   example `sc-billing-{environment}-deploy`) and the `azureSubscription` in
   `image.yml`, and pass the same patterns to
   [bootstrap](../delivery/docs/bootstrap.md#split-ci-identities-and-naming)
   `--ado-service-connection`. For staging and prod, also
   assign the lock-writer custom role from
   [deletion locks](../delivery/docs/bootstrap.md#deletion-locks) before the first
   deploy; the stack's `CanNotDelete` locks otherwise fail with `AuthorizationFailed`.
3. On every `azure-deploy-<environment>` service connection, add *Branch control* (allow
   only `refs/heads/main`, require branch protection) and *Required template*
   (`packages/delivery/azure-devops/extends/azure-deploy.yml` from the pinned
   `delivery` repository). Add the same *Branch control* to every
   `azure-image-<environment>` connection. Keep approvals off the connections: the
   deploy connection's checks gate the preview stage too.
4. Pre-create the `dev`, `test`, `staging` and `prod` environments with *Approvals*,
   *Exclusive lock*, *Branch control* and *Required template*, as in the
   [delivery setup](../delivery/docs/deploy.md#azure-devops). Environment approvals
   gate the `image.yml` job and the deploy stage, so a release asks twice; the
   preview stage passes only the connection checks.
5. Create variable group `<project>-<environment>` per environment with
   `AZURE_RESOURCE_GROUP` (Bicep) or `TFSTATE_STORAGE_ACCOUNT` (Terraform).
6. Make `ci.yml`, `iac.yml` and, when emitted, `ci-web.yml` required build policies
   on `main`, together with the
   approver, comment-resolution and work-item-linking policies in the
   [branch policy baseline](../delivery/docs/consuming.md#azure-pipelines).
   Register the web pipeline separately and supply its reviewed `BUN_SHA256`;
   the generated web README specifies the archive/version. Require its success
   for the same commit before manual image delivery; emitting it does not
   automatically create a cross-pipeline deployment dependency. With
   `renovate=true`, these policies are what Renovate's auto-complete waits for;
   the approver policy keeps a person in the loop, and the work-item policy
   needs `azureWorkItemId` in `renovate.json`. Grant the pipeline's build
   service identity Read, Contribute, Create branch and Contribute to pull
   requests on the repository, as the generated README describes.
7. To deploy, run `image.yml` on `main` for the environment (select an agent pool
   with private-registry access for staging/prod), copy the printed digest, then
   run `deploy.yml` with that `image` and, for staging/prod, the same private
   `pool`. For the first deployment of an environment, run `deploy.yml` with
   `registryBootstrap` set before building the image. To require a 2xx readiness
   response after the deploy, also set `healthUrl` to an HTTPS URL such as
   `https://<host>/health/ready`; the default `none` skips the check, and a
   `registryBootstrap` run skips it because it deploys no app.

**Limitation: `image.yml` extends no toolkit template.** It is an inline
deployment job, so the environment's *Required template* check in step 4 blocks its
runs, and its main-only test is pipeline YAML that a branch can edit. Choose per
environment: keep *Required
template* and push images through another reviewed path, or leave it off and
rely on *Branch control* (with branch protection on `main`), the per-pipeline
connection authorization and environment approvals.

Unlike GitHub, the digest is handed over manually, because the delivery deploy
template has no image-build stage. The deploy template rejects anything other
than a `registry/repository@sha256:` digest, and Terraform additionally requires
the environment's own registry.

### GHCR private pull is not implemented

This applies to `registry=ghcr` only.
GHCR packages may be private on first publication. A successful authenticated
push does not mean Container Apps can pull the image. Azure's managed-identity
pull support here is for **ACR**, not GHCR, and the delivery module has no GHCR
username/password input. No GitHub token is passed to the runtime.

For this generated workflow, the operator must explicitly approve public image
disclosure, publish once through the standalone Image workflow if needed, and
manually configure the package as publicly readable. Dispatch defaults the
`public-ghcr` acknowledgement to false; even an acknowledgement cannot bypass the
anonymous digest check. **No workflow changes package visibility.** If the image
must remain private, regenerate or update with `registry=acr`. Do not make
private application images public merely to satisfy the starter.

## Alerts and existing receivers

Every deployed app gets five metric alerts with the module's default
thresholds: restarts, HTTP 5xx, CPU, memory and latency (see the
[alerts module](../delivery/infra/container-apps-alerts/README.md#what-is-included)).
Who is notified, and how, is one choice per environment file
(`infra/<stage>.bicepparam` or `infra/<stage>.tfvars`):

| Choice | Use for | Bicep / Terraform settings |
| --- | --- | --- |
| Email list | Simple email-only notification; the stack creates the action group | `alertEmailReceivers` / `alert_email_receivers` = addresses; group ID empty; unmonitored false |
| Existing action group | Teams, SMS, voice, ITSM, Logic Apps or a shared on-call group, configured by its owner | `alertActionGroupResourceId` / `alert_action_group_resource_id` = the group's ARM ID; receivers empty; unmonitored false |
| Unmonitored | Dev/test only; rules exist but notify nobody (generated default there) | `alertsUnmonitored` / `alerts_unmonitored` = true; receivers and group ID empty |

Generated staging/prod files contain `REPLACE_WITH_ACTION_GROUP_ARM_ID`, which
environment validation rejects until replaced.

Alert destinations are caller-owned environment **parameter-file configuration**,
not Copier answers. Set `alertEmailReceivers` / `alert_email_receivers` to create
an email-only group, or supply `alertActionGroupResourceId` /
`alert_action_group_resource_id` for an existing Azure Monitor action group.
The latter is preferred for Teams and can include email or Logic Apps receivers
too. These destinations are mutually exclusive; no transport selector is needed.
The module never reads, imports or modifies an existing group.

The operator configures/enables/tests the receivers in the existing group and
owns that resource and its workflow connections. An ID alone cannot prove a Teams
receiver exists or can deliver. Establish an incident owner and test the actual
receiver using the action group's Test feature and a controlled non-production
failure; see the [operator procedure](../delivery/infra/container-apps-alerts/REFERENCE.md).
No relay is built. No raw Teams webhook is accepted in Copier answers,
per-env parameters, state or preview artifacts, nor is the receiver payload read
back into the stack. Missing or conflicting destinations fail explicitly.
Dev/test parameter files opt out through `alertsUnmonitored=true` /
`alerts_unmonitored=true`: rules still exist but notify nobody. To connect
notifications, set it false and provide a destination. Staging/prod prohibit opt-out and contain an existing-group
placeholder that must be replaced before dispatch.

For example, in the caller's Bicep environment file:

```bicep
param alertsUnmonitored = false
param alertEmailReceivers = []
param alertActionGroupResourceId = '/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/alerts/providers/Microsoft.Insights/actionGroups/operations'
```

Or in Terraform:

```hcl
alerts_unmonitored             = false
alert_email_receivers          = []
alert_action_group_resource_id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/alerts/providers/Microsoft.Insights/actionGroups/operations"
```

These are synthetic IDs: replace them with reviewed, existing resources. Switching
a deployed stack from its stack-owned email group to an external group is a
separate ownership transition: Terraform plans deletion of the owned group;
Bicep incremental deployment leaves it behind. Do not reference a stack-owned
group as "external" without an approved state/ownership migration.

## Application settings and existing resources

With Azure IaC, `data=postgresql` and `ai_service=text` select both application
integrations and shared-module provisioning. `auth=entra-bearer` requires a
caller-owned app registration and trust settings. `cache=redis` is not
supported with Azure IaC, as described above.

Use `environmentVariables` / `environment_variables` for additional nonsecret
**string** settings, and `secretReferences` / `secret_references` for credentials
backed by existing Key Vault secrets. Both default to empty. Caller settings and
secret destinations cannot collide with provisioner-owned connection/identity
settings, ignoring case. Collisions fail validation; there is no overwrite
fallback, including for the selected services' password/API-key slots.
`APP_ENVIRONMENT` is required by the runtime and always provisioned as the exact
cloud stage; it is reserved in both user maps. Local Compose uses `local`.

The API starter also emits secret-free `.env.dev.example`, `.env.test.example`,
`.env.staging.example` and `.env.prod.example`, in addition to the local
`.env.example`. Copy one to `.env` explicitly for a host-process run; process
environment values still take precedence. Stage files are not auto-selected or
merged. Cloud PostgreSQL/AI examples use explicit managed identities without
password/API-key slots; non-Azure examples keep password/key authentication and
remote TLS. Fill empty required fields from approved outputs and secret stores.
These files neither provision nor deploy anything and are not uploaded by the
pipelines. Deployed apps keep the IaC-injected configuration described below;
local Compose is not a staging/production deployment path.

| Selection | Nonsecret environment settings | Key Vault-backed environment destinations |
| --- | --- | --- |
| Provisioned PostgreSQL | Generated `APP_POSTGRES_HOST`, `APP_POSTGRES_DATABASE`, `APP_POSTGRES_USER`, `APP_POSTGRES_ENTRA_AUTHENTICATION=true`, `APP_POSTGRES_MANAGED_IDENTITY_CLIENT_ID` | None; password authentication is disabled |
| Azure Redis | Not supported with Azure IaC | No key fallback |
| Entra bearer | `APP_AUTH_TENANT_ID`, `APP_AUTH_CLIENT_ID`, `APP_AUTH_AUDIENCE`, `APP_AUTH_ORIGIN`; `APP_AUTH_SCOPES` / `APP_AUTH_ROLES` JSON arrays with at least one permission. The pre-build check rejects deployment until these are set | None; do not substitute the runtime identity for the API's trust configuration |
| Provisioned text AI | Generated `APP_AI_API_BASE` (OpenAI v1 endpoint), `APP_AI_MODEL=openai/<deployment>`, `APP_AI_ENTRA_AUTHENTICATION=true`, `APP_AI_MANAGED_IDENTITY_CLIENT_ID` | None; API key/version inputs are rejected |

Encode arrays/objects as strings, not nested IaC objects. Deploy once without
secret references, then grant the stack's `runtimeIdentityPrincipalId` /
`runtime_identity_principal_id` output Key Vault Secrets User at the approved
vault/secret scope, verify vault DNS/network reachability, and add the
references. A revision whose identity cannot read a referenced secret fails to
start. Deploying a secret URL does not grant access or read its value into the
template. Existing secrets remain caller-owned; selected service resources belong
to this stack. The deployment identity needs reviewed authority for AI role
assignments as well as telemetry; default bootstrap role constraints may need an
explicit operator-approved extension. Never grant broad Owner as a shortcut.

### PostgreSQL database-role bootstrap prerequisite

The stack assigns its runtime identity to ACA and configures a **separate,
caller-selected Entra administrator** on PostgreSQL. It does not silently grant
the app administrator rights. A client ID, ARM role assignment or successful IaC
apply does **not** create a database principal. Initial app readiness can fail
until this explicit data-plane step is completed.

Connect over TLS from a network/DNS-authorized host as that Entra administrator.
Using the identity name `<namePrefix>-identity` and the stack's
`runtimeIdentityPrincipalId` / `runtime_identity_principal_id` output, create
the service principal mapping with PostgreSQL's
`pgaadauth_create_principal_with_oid('<identity-name>', '<principal-object-id>',
'service', false, false)`. Run it in the server's `postgres` database, then grant
CONNECT on the selected application database. In that database grant USAGE on
the application schema and only the required table/sequence privileges; migration
ownership and default privileges belong to the separately reviewed migration
role. Do not grant the app superuser, database ownership or administrator status.
Verify the mapping and grants before retrying readiness. The starter does not
support an unattended first run and provides no wrapper for this step.

### Text AI configuration

The caller supplies model, pinned version, deployment SKU and capacity explicitly;
regional availability/quota must be checked by the operator. The generated endpoint
is the module's `https://<name>.openai.azure.com/openai/v1/`, not the project endpoint.
Its Entra audience is `https://ai.azure.com/.default`. The generated runtime uses
per-inference async token acquisition with timeout and credential cleanup; no
API key or API version is supplied for v1. Live inference remains operator work. No inference
call or quota verification is made by rendering or offline tests.

Example Bicep values (add only settings for the app's selected services):

```bicep
param environmentVariables = {
  APP_AUTH_SCOPES: '["read"]'
}
param secretReferences = []
```

Equivalent Terraform fields (`.tfvars` and the pre-build check accept literals only,
not `jsonencode()`):

```hcl
environment_variables = {
  APP_AUTH_SCOPES = "[\"read\"]"
}
secret_references = []
```

These examples show encoding, not a complete configuration for every selection.
Names must match `[A-Za-z_][A-Za-z0-9_]*`. Duplicate secret destinations, overlaps
between plain and secret settings, and the six module-owned telemetry names are
rejected. The telemetry names stay reserved even while export is disabled.
Environment-name uniqueness, reserved-name and credential-slot checks ignore case
across both inputs while preserving accepted names, including single lowercase
nonsecret settings.
Credentials such as `OTEL_EXPORTER_OTLP_HEADERS` must use Key Vault references,
never the plain map. Provisioned-service credential slots are rejected in both
maps rather than overriding managed identity. Other arbitrary values cannot be
classified as secret automatically; callers must review them before committing
parameters or uploading previews.

## Rollback and offline evidence

Before deployment, roll back paired canonical module and generated-root changes
together so their interfaces stay compatible. The alerts child module's
`moved` block maps the email-owned group from `notify` to `notify[0]`; there
is no general root-level migration block. Other ownership changes require
reviewed `moved`/import operations. A source downgrade can require a reverse
address migration.

After operator deployment, reverting source does **not** undo resource creation,
image publication, role assignments, accumulated telemetry, public image
disclosure or Terraform state changes. Switching `registry` from `ghcr` to `acr`
adds a registry, AcrPull/AcrPush assignments and, for staging/prod, locks;
switching back does not remove them, and prod-like locks block deletion until
an approved operator removes them. Redeploy an earlier reviewed digest and
configuration through the same preview/approval path; do not destroy resources or
delete state as a rollback shortcut. A publicly disclosed image cannot be made
undisclosed again. Review removals, log retention and role-assignment ownership
separately. Production availability, private topology and deletion locks must not
be downgraded as a rollback shortcut. Changing an existing ACA environment to
internal networking can require replacement: review migration, DNS, traffic and
data retention before applying. Splitting an existing dev state does not migrate
its resources into the other environments. Never copy a state file to create a
new environment.

Run the relevant checks from the toolkit's already provisioned environment:

```powershell
uv run --locked --no-sync python -m pytest `
  tests\integration\delivery\infra\test_container_apps.py `
  tests\integration\delivery\infra\test_container_apps_alerts.py `
  tests\integration\starter\test_iac.py `
  tests\integration\starter\test_deploy.py -q
task verify
```

The tests cover invalid/reserved/colliding environment names, compiled setting
and secret-reference forwarding, existing-group conflicts, no-IaC omission,
immutable module references and generated formatting. Workflow checks include
permission policy, Bash syntax and mocked public/private anonymous-pull responses
for GHCR, the ACR bootstrap/deploy ordering, and Azure DevOps parameter names
against the delivery extends templates.
These are not hosted runs. Keep temporary test output outside the checkout.

Tests simulate pinned Git blob responses from working-tree delivery sources for
relocation compilation; this is **not** certification of a published kit commit.
Operator review/publication and a real-commit vendoring replay remain required.
A separate read-only Git test proves committed MIT license blobs can be
read while working-tree byte reads are forbidden. Native tool versions differ;
an older installed compiler is not certification of the workflow's pinned CLI.
`STARTER_TERRAFORM_CACHE` may point to a matching, already initialized
`.terraform` directory for offline provider validation; set `STARTER_KIT_COMMIT`
to its reviewed module commit (otherwise tests use a synthetic SHA).
`CONTAINER_APPS_AZAPI_MIRROR` (a reviewed AzAPI `2.13.0` plugin directory) enables
mocked first-apply plans of generated roots against working-tree modules: the
minimal stack, and PostgreSQL plus AI selected for each of `dev`, `test`,
`staging` and `prod`. They prove the stack-owned identity keeps module counts
known and that the stage, network and keyless AI settings reach the plan.
Missing caches or `actionlint` are explicit skips, never automatic installations.
Only installed module/provider code is copied into the test sandbox; backend
metadata and cached state are not copied.
Provider-backed tests for both canonical modules also require the reviewed
AzAPI `2.13.0` mirror; providerless validation is not a substitute. The tests
perform no provider installation, hosted workflow, cloud query, preview or apply.

## Official behavior references

- [GitHub reusable workflows](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows):
  workflow calls, outputs and permission constraints.
- [GitHub variables](https://docs.github.com/en/actions/reference/workflows-and-actions/variables):
  repository/environment variable scope.
- [GitHub Container registry](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry):
  authentication, package visibility and anonymous public pulls.
- [Azure managed-identity image pulls](https://learn.microsoft.com/en-us/azure/container-apps/managed-identity-image-pull):
  ACR pull authorization; it is not GHCR authentication.
- [Azure Monitor action groups](https://learn.microsoft.com/en-us/azure/azure-monitor/alerts/action-groups):
  email receivers and webhook/Logic Apps transport.
- [Container Apps environment variables](https://learn.microsoft.com/en-us/azure/container-apps/environment-variables):
  plain settings, secret references and last-wins duplicate behavior (rejected here).
- [Container Apps secrets](https://learn.microsoft.com/en-us/azure/container-apps/manage-secrets):
  Key Vault references and runtime managed-identity prerequisites.
- [Metric alert action references](https://learn.microsoft.com/en-us/azure/templates/microsoft.insights/2018-03-01/metricalerts):
  action group resource IDs rather than receiver payloads.
- [Terraform sensitive data](https://developer.hashicorp.com/terraform/language/manage-sensitive-data):
  sensitive values can remain in state and plan files.
- [Delivery contract](../delivery/docs/deploy.md): exact inputs, OIDC, preview
  artifacts, state key, environment protection and operator responsibilities.
