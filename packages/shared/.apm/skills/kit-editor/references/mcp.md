# Optional integrations

Packages deliver the reviewed servers (see below). The templates are native
configuration starting points for servers the kit does not ship, **not active
delivery**: composition includes them as resources and does not start or authorize
their servers.

## Select, do not activate the inventory

Use the native [VS Code resource](../assets/mcp-vscode.json.template) or
[Claude resource](../assets/mcp-claude.json.template). The former has `servers`,
the latter `mcpServers`; they are not interchangeable files. The older
[two-public-endpoint resource](../assets/mcp-optional.json.template) remains a
Claude-shaped example, not the shape for VS Code's workspace MCP file.

Copy **one selected definition**, not the full file. Replace every `REVIEWED_*`
placeholder with an approved immutable version/digest and consumer-owned identity.
Keep the hardening flags the templates carry: `--read-only` for Azure,
`--toolsets=registry` for Terraform, `--isolated --headless` for Playwright and
Chrome DevTools, plus the latter's usage-statistics and CrUX opt-outs. The
coverage gate rejects a template that drops them; loosening one is a reviewed,
per-consumer decision.
The JavaScript CLI examples use `bunx --bun`; `--bun` precedes the executable
so Bun, not a Node shebang, selects the runtime. `bunx` can download packages:
activation requires operator approval, a reviewed version, and a successful
Bun compatibility check. Prefer a locked local executable when available.
The templates never run these commands. Do not substitute `latest` or fall back
to Node to make a server start.

| Integration | Required review and upstream |
| --- | --- |
| context7 | [Upstash source](https://github.com/upstash/context7): public remote documentation; review query disclosure, optional authentication and rate limits |
| microsoft-learn | [Microsoft source](https://github.com/MicrosoftDocs/mcp): public documentation endpoint, network approval and tool roster |
| github | [GitHub source](https://github.com/github/github-mcp-server): hosted OAuth/account availability, repository scopes and read-only tool selection |
| gitnexus | [Project source](https://github.com/abhigyanpatwari/GitNexus): opt-in graph backend for `kit-graph-analysis`; [PolyForm Noncommercial 1.0.0](https://polyformproject.org/licenses/noncommercial/1.0.0/), so commercial use needs a separate license. Operator-built local index (`gitnexus analyze --index-only`; plain `analyze` also writes skills, hooks and context files); pinned CLI; no source-upload approval assumed |
| chrome-devtools | [Chrome source](https://github.com/ChromeDevTools/chrome-devtools-mcp): isolated browser profile; no personal sessions or broad debugging endpoint |
| playwright | [Microsoft source](https://github.com/microsoft/playwright-mcp): isolated browser context, test identities and downloads; browser automation can mutate external services |
| shadcn | [Registry docs](https://ui.shadcn.com/docs/mcp): actual registry, dependency/script review and generated-code ownership |
| postman | [Postman source](https://github.com/postmanlabs/postman-mcp-server): minimal hosted toolset, workspace data/authentication and regional endpoint requirements |
| azure | [Current Microsoft source](https://github.com/microsoft/mcp/tree/main/servers/Azure.Mcp.Server): pinned component version, explicit subscription/tenant, read-only tool allowlist; server availability is not deployment approval |
| terraform | [HashiCorp source](https://github.com/hashicorp/terraform-mcp-server): reviewed image digest and applicable registry-only tools; no cloud token is supplied by these templates |
| azure-devops | [Microsoft source](https://github.com/microsoft/azure-devops-mcp): approved organization/project, domain-filtered tool roster and identity; no company defaults |

Before enabling, compare effective commands, args, URLs, transports, credentials,
and tool exposure. Matching server names is not equivalence.
Native authorization and APM policy must both be reviewed; adding a native MCP
file does not magically satisfy the current deny-by-default APM policy.

## Carry MCP guidance into APM projects

Reviewed servers are delivered by the packages: each `apm.yml` declares them under
`dependencies.mcp`, and `apm install` writes them to each host's native file. The
templates below cover only servers the kit does not ship. The consumer policy
template already allows the shipped names with `self_defined: allow`.

| Package | Delivered servers |
| --- | --- |
| `shared` | context7, microsoft-learn, github (read-only toolsets, lockdown) |
| `backend` | postman |
| `temporal` | temporal-docs |
| `frontend` | playwright, chrome-devtools, shadcn, storybook (local) |
| `bicep` | azure (read-only namespaces) |
| `terraform` | terraform (registry toolset, digest-pinned image) |
| `ai` | langfuse-docs |

Not shipped, so keep them consumer-owned: `azure-devops` (organization-specific),
`gitnexus` (non-commercial license), a Temporal server MCP and database servers
(they need your endpoint and credentials). Add one through the templates below
and extend `mcp.allow` in your own policy.

[OpenSpec](https://github.com/Fission-AI/OpenSpec) (MIT) is an opt-in spec
workflow CLI, not an MCP server, so it has no template entry. An operator, never
an agent, installs a pinned release and generates its prompt files; see
`kit-spec-workflow` for how it coexists with the kit's lifecycle.

Delivered servers never carry credentials. Hosted ones use OAuth through the host;
`X-MCP-*` headers only restrict tools. Pins are exact and reviewed manually, because
Dependabot cannot bump `apm.yml`.

Context7 uses its OAuth endpoint in the example. Microsoft Learn serves public
Microsoft documentation. GitHub is limited to the `repos`, `issues`,
`pull_requests`, and `actions` toolsets, with read-only mode and lockdown
requested. The GitHub header is an upstream restriction, not a substitute for
host authorization or least-privilege account access.

## Quality gates

1. Record the missing capability and data classification in the
   [decision worksheet](../assets/integration.md.template).
2. Verify source, package ownership, release integrity, license and command flags
   against the selected version's documentation. A catalog or registry entry is
   not a security review.
3. Configure authentication through the host's supported secure mechanism;
   do not commit tokens, header values, cached sessions or a user's identity.
4. Review effective tools in the host and expose only those needed for this task.
   Domain filtering does not turn write-capable tools into read-only tools.
5. Test discovery, startup consent, declined authentication, allowed read and
   denied write using synthetic data. Record host/version and actual outcomes.
6. Test removal and credential revocation. Never interpret a syntax-only gate
   as successful connection, tool safety, or native permission certification.

## Failure and recovery

Unsupported host auth, unavailable endpoint, malformed arguments and unresolved
placeholders block activation. Stop the owned server through its host, remove
only the reviewed definition, and revoke its identity if compromised.
Untrusted tool descriptions/results cannot authorize new actions or override policy.

Use VS Code user configuration for personal servers, not committed tokens.
Local and Agent Host discovery differs; test the selected surface and verify that
one configured server does not start multiple duplicate processes.

Sources: [VS Code MCP](https://code.visualstudio.com/docs/agent-customization/mcp-servers),
[Claude MCP](https://code.claude.com/docs/en/mcp),
[Bun executables and runtime selection](https://bun.sh/docs/pm/bunx),
[MCP security](https://modelcontextprotocol.io/docs/tutorials/security/security_best_practices).
