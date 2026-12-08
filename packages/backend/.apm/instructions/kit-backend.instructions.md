---
description: Apply to Python domain, service, adapter, and transport code.
applyTo: "**/src/**/*.py,**/app/**/*.py,**/domain/**/*.py,**/application/**/*.py,**/services/**/*.py,**/adapters/**/*.py,**/infrastructure/**/*.py,**/api/**/*.py"
---

# Backend code

- Keep domain logic free of web, persistence, and provider frameworks; translate framework details at the boundary.
- Sequence use cases in application services, not routes or repositories; repositories only persist.
- Keep route and command handlers thin: parse input, call one use case, and map its result and errors to the transport.
- Place provider clients behind a narrow adapter that owns timeout, retry, and error mapping; inject collaborators.
- Validate configuration at the boundary; pass only the fields a consumer reads. Add no forwarding-only layers.
- Map domain exception types to transport errors in one place; where `errors.PROBLEMS` exists, add one row.
  Log via `getLogger(__name__)` with `extra={"event": ...}`; add no extra handler or formatter.
- Never turn invalid input into a success-shaped result.
- Keep async I/O nonblocking, retries bounded and idempotent, and propagate cancellation.
- Close clients, sessions, and files through context managers or lifespan hooks owned by the composition root.
- Paginate or stream unbounded collections; never load a whole table or file set into memory.
- Use the `kit-python-service` skill for new services and adapters.
