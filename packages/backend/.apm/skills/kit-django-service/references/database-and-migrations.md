# Database and migrations

Reviewed 2026-11-23.

## Native ORM and transaction boundaries

Keep models, constraints, managers/querysets, and migrations in their owning
[feature app](service-layout.md). Use model methods for row-local behavior,
querysets for reusable query policy, and a service function when a workflow
coordinates multiple writes or external effects; no repository wrapper is
required for ordinary ORM access.

- Validate transport input at the boundary, but enforce uniqueness and other
  storage invariants with database constraints. `Model.save()` does not call
  `full_clean()` automatically.
- Scope querysets to the authorized caller before fetching objects. Use
  `select_related()`/`prefetch_related()` for the relationships actually
  serialized; measure query counts rather than eager-loading everything.
- Keep multi-write invariants inside short `transaction.atomic()` blocks.
  Use `select_for_update()` where row locking is needed, inside a transaction.
  Do not hold locks while making remote calls.
- Schedule effects that require a successful commit with `transaction.on_commit()`.
  This is not durable message delivery; use the project's outbox/retry
  mechanism when loss after commit is unacceptable.
- Async views must use supported async ORM methods or call a synchronous
  transaction function via `sync_to_async(thread_sensitive=True)`. Django
  5.2 does not support async transactions; do not disable async-safety checks.

## PostgreSQL connection

- Use the built-in `django.db.backends.postgresql` engine with psycopg 3
  (`psycopg[binary]`).
- `CONN_MAX_AGE` (seconds) keeps a connection per worker thread across
  requests; `CONN_HEALTH_CHECKS=True` validates a reused connection before
  the request uses it. With gunicorn `gthread`, budget up to
  `replicas x workers x threads` per database alias for web workers, plus
  background workers, release jobs, and operational headroom.
- `OPTIONS` passes psycopg arguments: `connect_timeout`, `sslmode=require`
  while `APP_POSTGRES_REQUIRE_TLS` is true (the default; only a local server
  sets it false), and `options="-c statement_timeout=..."` to bound queries.
  `APP_POSTGRES_STATEMENT_TIMEOUT_MS` sets it (default 5000, 0 for no limit).
- Settings come from `APP_POSTGRES_HOST`, `APP_POSTGRES_PORT`,
  `APP_POSTGRES_DATABASE`, `APP_POSTGRES_USER`, and either
  `APP_POSTGRES_PASSWORD` (local) or `APP_POSTGRES_ENTRA_AUTHENTICATION=true`
  with `APP_POSTGRES_MANAGED_IDENTITY_CLIENT_ID`; the environment module
  rejects any other combination and Entra without TLS.
- Django 5.1+ supports a psycopg pool (`OPTIONS["pool"]`). Do not use it with
  Entra tokens: pool connection arguments are captured once and later logins
  would present an expired token.
- Under ASGI, disable persistent connections (`CONN_MAX_AGE=0`) as Django
  recommends; the bundled settings use the WSGI profile. Evaluate backend
  pooling separately with the authentication constraints above.

## Microsoft Entra managed identity

The [backend template](../assets/entra_postgresql_backend.py.template),
copied to `app/postgresql/base.py`, subclasses the PostgreSQL
`DatabaseWrapper` and overrides `get_connection_params()` to set `password` to
`ManagedIdentityCredential(client_id=...).get_token("https://ossrdbms-aad.database.windows.net/.default").token`
for every new physical connection. Set `ENGINE` to `app.postgresql`, `USER` to
the identity's database role, and the extra database key
`MANAGED_IDENTITY_CLIENT_ID` to the user-assigned identity; the backend reads
it from `settings_dict`, so psycopg never sees it. A token is checked only at
login, so persistent connections remain valid after it expires. Each acquisition
owns a credential context that closes on success or failure; there is no cached
credential singleton. Azure identity or transport failures (`AzureError`) become
chained `django.db.OperationalError` values, so readiness reports a generic 503.
The [operations qualification](operations.md#health) explains why these calls
do not yet satisfy an end-to-end platform probe deadline.

## Migrations

Use Django migrations for Django model state, not Alembic revisions. Inspect
each app's dependency graph and applied history; multiple apps naturally have
separate leaves, not one global Alembic head. Resolve conflicting leaves in
the same app by reviewing the operations and dependencies, not renumbering
already-applied files.

Run inspection commands from the consumer project containing `manage.py`,
with installed dependencies, configured settings, and an explicitly isolated
test database. The uv prefix reuses the environment without installing.
Release execution is a separate operator action.

| Stage | Command | Purpose |
| --- | --- | --- |
| Inspect | `uv run --locked --no-sync python manage.py showmigrations --plan` | Lists migration order and applied status |
| Inspect | `uv run --locked --no-sync python manage.py migrate --plan` | Lists pending operations without applying them |
| Author | `uv run --locked --no-sync python manage.py makemigrations` | Writes model-state changes for review and commit |
| CI | `uv run --locked --no-sync python manage.py makemigrations --check --dry-run` | Fails when model state changed without a migration |
| CI | `uv run --locked --no-sync python manage.py migrate` against an ephemeral database | Checks migrations apply from empty |
| Release | `django-admin migrate` with `DJANGO_SETTINGS_MODULE` configured, in a one-off job before shifting traffic | Applies schema once, with its own identity and migration timeouts |
| Never | `migrate` in the web container start command | Replicas race, start-up stalls, and a failed migration crash-loops the app |

Phase changes with expand-contract and review lock risk per companion skill
kit-database-migrations, reference `SKILL.md`;
`sqlmigrate <app_label> <migration_name>` prints SQL for a chosen migration,
not the effects of arbitrary Python data code.

- Review generated operations; autodetection does not establish safe rollout,
  correct renames, or data conversion semantics. Commit the migration with
  its model-state change; do not rewrite shared applied history.
- Separate schema changes from data backfills. In `RunPython`, get historical
  models with `apps.get_model()`, not imports of current models; declare
  dependencies on any other app state used. Use
  `schema_editor.connection.alias` for queries on the migration's database.
- Supply a real reverse function when reversible; omitting `reverse_code`
  makes `RunPython` irreversible. Do not use `RunPython.noop` to claim a
  destructive change can be undone.
- Keep large backfills batched and resumable. On PostgreSQL, consider a
  non-atomic migration with bounded batch transactions rather than one
  release-long transaction; document partial-failure recovery.
- Use Django's `AddIndexConcurrently`/`RemoveIndexConcurrently` only in a
  migration with `atomic = False`. Alembic autocommit snippets and
  `check_migration_safety.py` do not validate Django operations.
- Rehearse from empty and the previous released state with representative
  rows on the production engine/version. Test model drift, graph conflicts,
  data conversion, and supported reversals; a clean `--check` alone is not a
  lock-risk or rollback test. If application fails, inspect applied history
  and partial effects before retrying; never use `--fake` just to silence it.

## Raw SQL

Prefer the ORM. With `cursor.execute` or `Model.objects.raw`, pass values as
parameters (`cursor.execute("... WHERE id = %s", [pk])`); never build SQL with
f-strings, `%`, `format`, or concatenation (`raw-sql-format` in the checker).

## Primary sources

- [Django 5.2 databases: PostgreSQL notes and persistent connections](https://docs.djangoproject.com/en/5.2/ref/databases/)
- [Django 5.2 migrations](https://docs.djangoproject.com/en/5.2/topics/migrations/)
- [Django 5.2 migration operations](https://docs.djangoproject.com/en/5.2/ref/migration-operations/)
- [Django 5.2 writing migrations](https://docs.djangoproject.com/en/5.2/howto/writing-migrations/)
- [Django 5.2 PostgreSQL migration operations](https://docs.djangoproject.com/en/5.2/ref/contrib/postgres/operations/)
- [Django 5.2 model instances and validation](https://docs.djangoproject.com/en/5.2/ref/models/instances/)
- [Django 5.2 querysets](https://docs.djangoproject.com/en/5.2/ref/models/querysets/)
- [Django 5.2 transactions](https://docs.djangoproject.com/en/5.2/topics/db/transactions/)
- [Django 5.2 async support](https://docs.djangoproject.com/en/5.2/topics/async/)
- [django-admin makemigrations and migrate](https://docs.djangoproject.com/en/5.2/ref/django-admin/)
- [Connect with managed identity to Azure Database for PostgreSQL](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/how-to-connect-with-managed-identity)
- [Microsoft Entra authentication for PostgreSQL flexible server](https://learn.microsoft.com/en-us/azure/postgresql/flexible-server/how-to-configure-sign-in-azure-ad-authentication)
- [Azure Container Apps jobs](https://learn.microsoft.com/en-us/azure/container-apps/jobs)
