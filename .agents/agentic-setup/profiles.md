# Profiles

The [catalog](../../catalog.json) is the authoring source for profile names,
bundle membership, inheritance and budgets. APM does not read that catalog.
The generated `profiles/` directories contain one compact meta-package manifest
per portable profile. Each manifest pins the selected source-package closure,
which lets a consumer install `backend` with one reference instead of listing
`shared` and `backend`.

For bundle technologies and rationale, see [technology coverage](technology-coverage.md)
and [design rationale](design-rationale.md).

## Profile map

| Profile | Effective bundles | Intended consumer |
| --- | --- | --- |
| shared | shared | Any repository that wants general development guidance |
| backend | shared, backend | Python services, APIs, persistence and packaging |
| frontend | shared, frontend | Accessible React and TypeScript clients |
| fullstack | shared, backend, frontend, coordination | Applications maintained across client and server |
| iac | shared, iac | Infrastructure, containers, CI and observability |
| terraform | shared, iac, terraform | Terraform on Azure |
| bicep | shared, iac, bicep | Bicep and ARM on Azure |
| remote-access | shared, iac, remote-access | SSH, bastion and remote access |
| workflows | shared, workflows | Specification, code-graph, duplication and simplification workflows |
| ai | shared, backend, ai | Python applications with model clients, retrieval and evaluation |
| temporal | shared, backend, temporal | Durable workflows and replay-safe tests |
| identity | shared, identity | Entra ID, OIDC, scopes and roles |

The toolkit-only `toolkit` selection is intentionally not published as a
consumer profile.

## Starter profiles

The finite scaffold combinations keep their generated manifests in
`profiles/starters/<slug>/` rather than alongside the base profiles. Their
catalog IDs and manifest names retain the `starter-` prefix; only the folder
slug omits it. The Copier starter references these packages without copying
their capabilities.

## Consumer installation

In the **consumer repository**, add exactly the profile you chose to its own
`apm.yml`, pinned to a reviewed Agent Kit release:

```yaml
dependencies:
  apm:
    - lfr-ai/agent-kit/profiles/backend#v0.1.0
  mcp: []
executables:
  allow: {}
```

Keep `executables: {allow: {}}` at the top level of the **consumer's root
manifest** before installation. This is the executable approval boundary,
separate from `apm-policy.yml`; see
[delivered hooks and MCP approval](../../docs/policy.md#delivered-hooks-and-mcp-servers).

1. Install the pinned profile with that boundary in place and inspect the
   selected packages and requested hooks/MCP definitions.
2. After explicit operator approval, run `apm approve <package>` for each
   reviewed package requiring executable approval (`--user` for user scope).
   Do not treat selecting or installing a profile as that approval.
3. Compile and audit with the consumer's reviewed policy, then commit its
   manifest and APM lockfile. Review native-host trust, authentication, tool
   permissions and startup separately before connecting MCP servers.

`dependencies.mcp: []` means the consumer adds no direct servers; the profile
still declares its selected MCP definitions. Delivered, executable-approved,
authenticated and actually started are distinct states; the manifest alone
does not establish which servers are active. See the
[complete walkthrough](../../docs/setup-completeness.md)
for policy, updates, rollback and source-versus-consumer responsibilities.

## Native role packages

The catalog composer still resolves role assets so this repository can render
its own Copilot and Claude projections from
[self.json](self.json). Each generated consumer profile pins the two native role
packages as dependencies; their files are not copied into each profile
directory. The APM smoke resolves the generated `shared` profile locally and
compares the role files APM installs for each target selection with the shared
renderer; it does not fetch a released tag, resolve every profile's closure, or
prove role discovery in a native host. See
[compatibility](../../docs/compatibility.md).

## Maintainer workflow

Edit canonical capability files under `packages/*/.apm/` and profile membership
in `catalog.json`. Never edit files under `profiles/` by hand. Rebuild and check
the generated APM meta-package manifests:

```powershell
task profiles:build
task verify -- source
task verify -- profiles
task apm:smoke
```

`profiles:build` refuses to overwrite an unowned file or independently edited
generated output. The ownership ledger at
[`profile-lock.json`](profile-lock.json) records hashes for every generated
file. The regular `task verify` includes the source and package checks.

## Other checks and limits

| Check | Command | Proves |
| --- | --- | --- |
| Source budgets and metadata | `task verify -- source` | Catalog, bundle manifests, resources, policy, and profile budgets are valid |
| Generated profiles | `task verify -- profiles` | Each compact manifest and ownership hash matches the catalog |
| APM delivery | `task apm:smoke` | The local `shared` profile installs native roles, then source packages install, compile and replay in disposable projects; it does not test a released profile dependency closure |
| Resource depth | `uv run --locked python -m scripts.checks.resources --json` | Linked references, assets and Python resource syntax |
| Inventory coverage | `uv run --locked python -m scripts.checks.coverage` | Original capabilities have replacements or recorded exclusions |
| Repository-owned roles | `task verify -- roles` | Native role projections match their source and ownership ledger |

These gates do not certify behavior inside a live IDE, model or cloud session;
see [compatibility](../../docs/compatibility.md).
