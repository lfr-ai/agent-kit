---
description: Apply to Python domain, service, adapter, and transport code.
applyTo: "**/src/**/*.py,**/app/**/*.py,**/domain/**/*.py,**/application/**/*.py,**/services/**/*.py,**/adapters/**/*.py,**/infrastructure/**/*.py,**/api/**/*.py"
---

# Backend code

- Keep domain logic free of web, persistence, and provider frameworks; translate framework details at the boundary.
- Sequence use cases in application services, not routes or repositories; repositories only persist.
- Keep route and command handlers thin: parse input, call one use case, and map its result and errors to the transport.
- Place provider clients behind a narrow adapter that owns timeout, retry, and error mapping; inject collaborators.
- Validate configuration at the boundary and pass only the fields a consumer reads.
- Do not add layers that only forward arguments.
- Define domain-specific exception types and map them to transport status codes in one place.
- Never turn invalid input into a success-shaped result.
- Make async I/O nonblocking; do not wrap synchronous work in an async signature or call blocking clients from the
  event loop. Keep retries bounded and idempotent; propagate cancellation.
- Close clients, sessions, and files through context managers or lifespan hooks owned by the composition root.
- Paginate or stream unbounded collections; never load a whole table or file set into memory by default.
- Use the `kit-python-service` skill for new services and adapters.
