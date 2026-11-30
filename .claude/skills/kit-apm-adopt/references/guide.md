# Adopt without erasing the existing setup

## Inventory and selection

Record repository, parent, user and plugin capabilities for each intended host.
Compare names, effective scopes, tool exposure and owned outputs. Preserve
consumer facts, application guards, private knowledge and independently owned
files. A smaller package is not isolation from parent/global context.

Pin exactly one generated profile meta-package to a reviewed release tag. APM
resolves its pinned source-package closure and the target-selected native role
packages; installation cannot narrow a profile to individual skills. Inspect
the resolved selection and provenance before compiling. Use the host's skill
selection for task focus.

## Executable approval

Before installation, put the approval boundary at the top level of the
consumer's root `apm.yml`, not in a dependency package or `apm-policy.yml`:

```yaml
executables:
  allow: {}
```

Inspect the selected packages and requested hooks/MCP definitions. Only after
explicit operator approval, run `apm approve <package>` for the reviewed
package (`--user` for a user-scope installation). Preserve the consumer's
policy and audit checks; executable approval is not a replacement for them.

Selected profile manifests deliver MCP definitions, including the shared
defaults; an empty consumer `dependencies.mcp` adds no direct servers but
does not remove the profile's declarations. Delivered definitions are not
evidence of approval, authentication, startup, or tool authorization. Review
endpoints, authentication, tool permissions and native-host trust/startup
separately before connecting a server.

## Quality gates

- Existing deployment/provenance is audited before regeneration.
- Selected source contains referenced resources and only approved role metadata.
- Real frozen install/compile is exercised in a disposable package.
- Consumer facts, knowledge links and app quality gates are filled and run locally.
- Native discovery, read-only denials, hooks and tool selection are tested in
  each exact host/version; file tests are not a substitute.
- Integrations require a separate endpoint/package, authentication, toolset,
  policy and startup review. Record delivered, executable-approved, and
  actually started integrations separately; never infer active MCP from a
  manifest alone.

## Failure and rollback

If installation would overwrite independently owned output, stop and resolve
ownership instead of forcing it. Keep previous revision, lock, manifest and
native settings. Roll back through the operator's reviewed workflow; do not
delete unknown files or change personal settings. Record unavailable native
checks and hosted protections as unverified.

Sources: [APM 0.35.1](https://github.com/microsoft/apm/releases/tag/v0.35.1),
[Agent Skills specification](https://agentskills.io/specification).
