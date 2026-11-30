---
description: Add or reorder FastAPI or Django middleware with a documented position and tests.
argument-hint: Middleware to add, e.g. "rate limit per API key" or "request body size limit"
agent: agent
---

# Add service middleware

Add one middleware concern to a FastAPI or Django service without breaking ordering,
context propagation, or the error contract.

## Input

- The user-supplied argument names the concern (correlation, access log,
  security headers, host check, CORS, rate limit, body limit, compression, or
  a custom one). Ask for limits, allowed origins or hosts, and the exempt paths
  when they are not stated and cannot be read from settings.
- Identify the framework from dependencies, imports, and app/settings wiring,
  not an `api/` directory. If ownership is unclear, resolve it before editing.

## Procedure

1. Select only the matching framework procedure. Load
   [kit-auth](../skills/kit-auth/SKILL.md) when the concern depends on the
   caller's identity.
   - FastAPI: load [kit-fastapi-service](../skills/kit-fastapi-service/SKILL.md) and its
     [middleware reference](../skills/kit-fastapi-service/references/middleware.md).
   - Django (including DRF): load [kit-django-service](../skills/kit-django-service/SKILL.md), then read
     [settings and middleware order](../skills/kit-django-service/references/settings-and-security.md)
     and [testing](../skills/kit-django-service/references/testing.md).
2. List the current middleware from the outside in. For FastAPI, read the
   factory and include Starlette's server error and exception middleware.
   For Django, read `MIDDLEWARE`: requests run top-down, responses in reverse.
   Preserve session-before-authentication dependencies and CSRF protection.
3. Choose the position from the documented order and write down why
   (which rejections must carry the headers it adds, which work it must
   precede). Keep the Django template's request-context and health ordering,
   but do not insert every new concern immediately after health. DRF
   authentication runs in the view, not in earlier Django middleware.
4. Write failing HTTP tests with the FastAPI app factory or Django test
   client as appropriate: the accepted case, the
   rejected case with status, `application/problem+json` body, and contract
   headers, and one exempt path. Exercise session-authenticated unsafe
   requests with CSRF checks enabled where sessions are supported.
5. For FastAPI, use a pure ASGI class (not `BaseHTTPMiddleware`) or configure
   the Starlette class. For Django, use its middleware callable contract and
   declare sync/async support honestly; do not copy an ASGI class into
   `MIDDLEWARE`. Validate tunables in the existing settings owner; no wildcard
   hosts or origins.
6. Build rejections with the project's problem builder so they carry the
   request id; never echo request content or tokens. Framework defaults do
   not guarantee that envelope; see
   [Django API errors](../skills/kit-django-service/references/api-and-drf.md).
7. For stateful middleware (rate limits, caches), depend on a store port and
   state whether the store is shared or per process; use the existing Django
   cache/service boundary rather than adding a wrapper without policy.
8. Install it in the factory or `MIDDLEWARE` at the chosen position and
   update the order comment.
9. Run the new tests and the project gate. Run `check_fastapi_wiring.py`
   only for FastAPI; use `check_django_settings.py` for Django. Neither
   static check proves runtime middleware ordering.

## Acceptance gates

- [ ] The framework and position in the factory or `MIDDLEWARE` are documented and justified.
- [ ] Accepted, rejected, and exempt paths each have a test.
- [ ] Rejections are problem details with the request id and correct headers.
- [ ] Settings validation rejects unsafe values; no secrets reach logs.

## Output

The resulting middleware order (outside in), the files changed, the settings
added, and the commands run with results.

Source for Django semantics:
[Django 5.2 middleware](https://docs.djangoproject.com/en/5.2/topics/http/middleware/).
