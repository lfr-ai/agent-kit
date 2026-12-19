# Backend package layout and composition root

First identify the framework and existing architecture from imports, settings,
and entry points. The layout below is for a typed Python backend that has
chosen Hexagonal Architecture (ports and adapters) with a layered core, not a
required rewrite of every service. For Django, start with native feature apps
in companion skill kit-django-service, reference `references/service-layout.md`;
models, querysets, app migrations, and Django startup remain framework-owned.
Add framework-free policy modules or adapter boundaries only when they earn
their cost; do not wrap every ORM call in a repository or service.

## Grow the layout only when it earns a boundary

Start from the existing project layout and actual responsibilities, not every
folder in the example. A small CLI or library may need fewer modules. Keep
cohesive records and helpers together; split when responsibilities or change
ownership diverge. Introduce a subpackage for a real cluster of modules with a
clear public API, not a speculative future layer or an arbitrary class count.
Follow native Python naming: `snake_case` modules/functions, `PascalCase` classes
and type aliases, and `UPPER_CASE` constants. PEP 8 recommends uppercase acronym
chunks in CapWords (for example `SMTPFactory` and `APMClient`, not `SmtpFactory`
or `ApmClient`); the bundled checker's `acronym-case` rule flags common acronyms
in class and type alias names, including `TypeAlias` declarations. It preserves
standard leading spellings `HttpOnly` and `XMLHttpRequest` (for example
`HttpOnlyCookieJar` and `XMLHttpRequestShim`) and checks acronym plurals such as
`URLsConfig` and `SMTPSClient`. Group only cohesive features and do not repeat
the folder in a module name: inside `invoicing/` prefer `service.py` over
`invoicing_service.py`; inside `infrastructure/` prefer `postgres.py` over
`postgres_adapter.py`
(the package names the role; compare Cosmic Python's `adapters/repository.py`).
Likewise, prefer intent-bearing symbols such as `ChatClient` and
`LiteLLMChatClient` over `ChatClientPort` and `LiteLLMAdapter` in new code.
Keep useful role names such as `Client` and `Repository`; `Error` remains the
standard exception suffix. No naming rule substitutes for `Protocol` checking
or inward dependency checks.
Flatten a subpackage that holds a single module. Preserve established
public imports rather than performing cosmetic breaking renames.

Use the selected `kit-consistency` naming/layout guidance for canonical names
and centralization decisions. Shared knowledge belongs to its semantic owner;
similar syntax does not justify a global registry, universal DTO or `common`
package. Preserve inward imports when extracting shared code. Renames must also
update entry points, fixtures, resource paths and known public import aliases.
Keep module constants with their semantic owner; share only when meaning and
reuse justify it, not in a central global constants dump. Local convention:
private `_UPPER` stays unannotated; public `UPPER` uses explicit `Final[T]`.

## Default layout

```text
src/<package>/
  __init__.py
  core/                 # domain: entities, value objects, domain services, ports
    models.py
    errors.py
    ports.py            # Protocol interfaces the core needs
    personal_data.py    # CPR value object and log masking
  application/          # use cases orchestrating the core through ports
    services.py
  infrastructure/       # adapters: database, HTTP clients, files, queues
    repositories.py
    clients.py
  presentation/         # transports: HTTP routers, CLI, message consumers
    api.py
    cli.py
  composition.py        # composition root: builds and wires everything
  settings.py           # typed configuration loaded once
  logging_setup.py      # handler and formatter configuration
tests/
  unit/                 # core and application with in-memory fakes
  integration/          # adapters against real or containerized services
  contract/             # transport contracts (HTTP schema, CLI output)
```

## Dependency rule

| Layer | May import | Must not import |
| --- | --- | --- |
| core | standard library, other core modules | application, infrastructure, presentation, frameworks |
| application | core | infrastructure, presentation |
| infrastructure | core (ports and models), drivers and SDKs | application services, presentation |
| presentation | application, core models for typing, transport framework | infrastructure |
| composition | everything | (nothing imports composition except entry points) |

Presentation receives fully built services from the composition root. It never
instantiates a repository or client itself; doing so couples the transport to a
storage choice and makes tests start real infrastructure.

[check_backend_wiring.py](../assets/check_backend_wiring.py) enforces these rules
statically:

```text
python check_backend_wiring.py src --package shop
python check_backend_wiring.py src --package shop \
    --forbid presentation:infrastructure --forbid core:application,infrastructure,presentation
```

Each `--forbid SOURCE:TARGET[,TARGET...]` names layers by their first segment
below the package. Relative imports are resolved before matching. With no
`--forbid`, the default rule is `presentation:infrastructure`.

## Ports

Declare ports as `typing.Protocol` classes in the core (or the application layer
when the port is a use-case concern). A port describes what the core needs in its
own vocabulary: `InvoiceRepository.get(invoice_id)`, not `execute_sql(...)`.

## Composition root

One module builds the object graph at process start:

1. Load settings once.
2. Configure logging once.
3. Construct adapters from settings (connection pools, HTTP clients).
4. Construct application services by injecting adapters through keyword-only
   constructors.
5. Hand the services to the transport (router dependencies, CLI commands).
6. Own shutdown: close pools and clients in reverse order.

Keep it explicit Python. A dependency-injection container is optional and only
pays off when the graph is large; explicit construction is easier to read, type
check, and debug.

See the [composition template](../assets/composition_root.py.template) for
resource cleanup and test overrides.

## Worked feature: check stock

Can the shop fill a request for three units? Trace one request through the
existing modules. These are responsibilities, not a file per step.

1. **Presentation.** Parse `{"sku": "A1", "quantity": 3}` into a request DTO.
   The handler converts its fields to `SKU(value="A1")` and
   `RequestedUnits(count=3)`. Reject a blank SKU or nonpositive count before
   any lookup. Call `service.can_fill(sku=sku, requested=requested)` without
   passing the DTO inward.
2. **Application.** Ask the core `StockReader` protocol for
   `available(sku: SKU) -> AvailableUnits`. The service compares
   `available.count >= requested.count`; it knows nothing about HTTP.
3. **Infrastructure.** `HTTPStockClient` implements that port. Bound the
   external call by the [request deadline](resilience.md). In the supplier's
   `{"on_hand": 5}`, validate `on_hand` as an integer, then construct
   `AvailableUnits(count=5)`.
   The [value object](dataclasses-enums.md) allows zero but rejects negatives.
   Translate malformed replies to the port's `InvalidStockResponseError`, not
   zero stock. Keep supplier payloads and exceptions inside the adapter.
4. **Presentation.** Return `{"can_fill": true}` for five available units.
   Map a [port failure](error-handling.md) to an upstream error, not `false`.

At startup, build the client with the validated endpoint and timeout, then
give the handler `StockService(stock=client)`. In a service test, inject a fake
`StockReader` instead: three available units satisfy the request; two do not.
Separately, feed the client a stub response of `{"on_hand": -1}` and assert the
typed error. Neither test needs a live supplier.

## Framework integration

- Django: use its app registry, settings, URLconf, and ORM lifecycle per the
  Django layout in companion skill kit-django-service, reference
  `references/service-layout.md`, not this container recipe.
  `AppConfig.ready()` is not a database bootstrap or
  migration hook. Shared business policy can be plain Python without forcing
  native apps into the layer table above.
- FastAPI: build the container in the lifespan handler, store it on
  `app.state`, and expose services through small dependency functions. Override
  those dependency functions in tests instead of patching modules.
- CLI: build the container in `main()` after argument parsing; pass services to
  command functions as arguments.
- Workers and schedulers: build the container once per process, not per job.

## Settings

Load configuration from the environment into a frozen, typed record at startup,
validate it, and fail fast with a message naming the missing or invalid key. Do
not read `os.environ` anywhere else. See
[settings.py.template](../assets/settings.py.template).

## Anti-patterns

- Module-level singletons created at import time (`db = Database(...)`): import
  order becomes wiring order and tests cannot replace them.
- Service locators (`get_service("invoices")`) inside business code: hides
  dependencies from signatures.
- Framework request objects passed into application services.
- `utils`/`helpers`/`common` packages that every layer imports.

## Sources

- [Alistair Cockburn: Hexagonal architecture](https://alistair.cockburn.us/hexagonal-architecture/)
- [Robert C. Martin: The Clean Architecture](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html)
- [Mark Seemann: Composition Root](https://blog.ploeh.dk/2011/07/28/CompositionRoot/)
- [PEP 544 - Protocols](https://peps.python.org/pep-0544/)
- [FastAPI: lifespan events](https://fastapi.tiangolo.com/advanced/events/)
- [FastAPI: testing dependencies with overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/)
- [Python Packaging User Guide: src layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/)
