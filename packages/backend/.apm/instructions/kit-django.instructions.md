---
description: Apply to confirmed Django settings, apps, views, models, entry points, and migrations.
applyTo: "**/manage.py,**/settings.py,**/settings/**/*.py,**/apps.py,**/views.py,**/views/**/*.py,**/models.py,**/models/**/*.py,**/middleware.py,**/migrations/**/*.py,**/urls.py,**/wsgi.py,**/asgi.py"
---

# Django

- Apply these rules only when imports, dependencies, and configuration identify Django; filenames alone are not proof.
  Use the `kit-django-service` skill for settings, health, database, serving, and test procedures.
- Read configuration only in the typed environment module and `settings.py`; everything else uses
  `django.conf.settings` and never reads `os.environ`.
- Derive `DEBUG` from the stage (local only); never commit a literal `SECRET_KEY` or `"*"` in `ALLOWED_HOSTS`.
- Keep views focused on HTTP; use native feature apps and ORM models without mandatory repository or service wrappers.
  Plain JSON views serialize explicitly; optional DRF uses serializers, not return annotations, for wire data.
- Keep `CsrfViewMiddleware`; exempt only views that verify bearer headers and accept no cookie/session authentication.
  Map API errors to the agreed problem contract without exception text.
- Keep request-context then health middleware first; liveness touches no dependency and readiness is bounded.
- Pass SQL parameters separately; never format values into `execute` or `raw`.
- Never block inside `async def`; use supported async ORM methods or a synchronous transaction function through
  `sync_to_async(thread_sensitive=True)`.
- Commit migrations for model-state changes; apply them in a release step, never at web start-up.
- Never log headers, bodies, query strings, or tokens.
