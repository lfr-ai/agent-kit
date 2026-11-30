# Runtime hardening: users, bases, health, signals

## Non-root users

- End every image with `USER <uid>:<gid>` using a fixed numeric non-zero ID
  (for example 10001). Numeric IDs make the runtime identity explicit without
  depending on a username lookup in `/etc/passwd`.
- Keep application files owned by root and read-only to the runtime user;
  give the process write access only to explicit volumes or `tmpfs` paths.
- Do not install `sudo`; do not rely on `setuid` binaries.

## Minimal bases

| Base family | Shell and package manager | Use when |
| --- | --- | --- |
| `*-slim` (Debian) | Yes | Default; broad compatibility with glibc wheels |
| `alpine` | Yes (musl libc) | Small images; verify native packages work with musl |
| Distroless | No | Hardened runtime; debug with ephemeral debug containers |
| `scratch` | No | Static binaries only |

Fewer packages mean fewer CVEs and less for an attacker to use. Choose the
smallest base that runs the application without workarounds, and rebuild on
base image updates.

## Health checks and probes

- Expose a cheap `/health/live` (liveness: process can serve) and
  `/health/ready` (readiness: required dependencies reachable). These match the
  Container Apps foundation; Compose `up --wait` and deployment gates check
  readiness, while image and platform liveness probes check only the process.
- `HEALTHCHECK` is used by Docker and Compose. For Azure Container Apps or
  App Service, configure the platform's health probes explicitly; an image
  health check alone does not configure managed-platform routing.
- Implement the check with tools already in the image (the interpreter);
  installing `curl` only for health checks enlarges the attack surface.
- Set `--start-period` so slow starts are not killed.
- A deployment probe must receive `2xx`, not an authentication redirect. Exclude
  the readiness route from platform authentication or use an authenticated probe;
  never treat a successful sign-in redirect as application readiness.

## Signals and shutdown

- Use exec-form `ENTRYPOINT ["binary", "arg"]`. Shell form wraps the process
  in `/bin/sh -c`, which does not forward `SIGTERM`.
- The kernel gives PID 1 no default signal handlers. Handle `SIGTERM` in the
  application (stop accepting work, drain, exit) or run an init process
  (`docker run --init`, Compose `init: true`).
- Align the shutdown budget: platform grace period (Compose
  `stop_grace_period` for local containers) must exceed
  the application's drain time.

## Runtime restrictions

- Run with a read-only root filesystem and mount `tmpfs` for scratch space.
- Drop all Linux capabilities and add back only what is required; set
  `no-new-privileges`.
- Set CPU and memory limits; size memory so the runtime (JVM heap, Node
  `--max-old-space-size`) fits below the container limit.
- Inject configuration through environment variables and secrets through the
  platform secret mechanism (files under `/run/secrets`, mounted secret
  volumes, or workload identity). Never bake them into layers.

## Compose layering

- `compose.yaml` is the base: services, hardening, health checks, limits, no
  host ports. `compose.override.yaml` is the development layer (loopback
  ports); `docker compose up` merges it automatically. Telemetry export is
  opt-in: configure an endpoint only when the collector shares the app's network.
- Passing `-f` skips the override, so CI and production-shaped checks run
  `docker compose -f compose.yaml config`, plus `up --wait` when the base
  carries every required setting. A pipeline that adds `-f compose.ci.yaml`
  must list `compose.yaml` first and re-list any override it still needs.
- Add a named layer (`compose.ci.yaml`, `compose.debug.yaml`) only for a
  distinct use, selected with `-f`; `.dev`/`.prod` suffixes are conventions,
  not Compose syntax. Skip `compose.prod.yaml` when the platform (for example
  Container Apps) runs production: it would have no consumer.
- Merge: maps merge by key and scalars are replaced. `ports`, `expose` and
  `tmpfs` append; `command`, `entrypoint` and `healthcheck.test` are replaced.
  `!override` replaces a list outright and `!reset` clears a value. Relative
  paths resolve against the first `-f` file. Use `profiles:` for optional
  services in one file and `include:` for separate stacks such as the
  observability fragment.
- Do not set `COMPOSE_FILE` in a shared `.env`: setting it disables the
  automatic `compose.override.yaml`, and its path separator is `:` on Linux and
  macOS but `;` on Windows, so one value breaks on the other platform.
- Validate every layer combination with `docker compose config --quiet`.

## Review checklist

- [ ] Final `USER` is a numeric non-root ID; files are root-owned read-only.
- [ ] Base image is the smallest that works, pinned by digest.
- [ ] Liveness and readiness are defined in the image or the orchestrator.
- [ ] Exec-form entrypoint; `SIGTERM` handled or an init process used.
- [ ] Read-only root filesystem, dropped capabilities, resource limits.

Templates: [Compose](../assets/templates/compose.yaml.template),
[Compose development override](../assets/templates/compose.override.yaml.template),
[Python Dockerfile](../assets/templates/Dockerfile.python.template),
[Node.js Dockerfile](../assets/templates/Dockerfile.node.template).

## Sources

- <https://docs.docker.com/build/building/best-practices/#user>
- <https://docs.docker.com/reference/dockerfile/#healthcheck>
- <https://docs.docker.com/reference/dockerfile/#entrypoint>
- <https://docs.docker.com/reference/cli/docker/container/run/#init>
- <https://docs.docker.com/engine/security/>
- <https://docs.docker.com/reference/compose-file/services/>
- <https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/>
- <https://docs.docker.com/reference/compose-file/merge/>
- <https://learn.microsoft.com/azure/container-apps/health-probes>
- <https://learn.microsoft.com/azure/app-service/monitor-instances-health-check>
