# Django APIs and optional Django REST framework

Reviewed 2026-11-24 for guidance consistency; not live runtime certification.

## Choose the existing boundary first

Inspect dependencies, `INSTALLED_APPS`, URLconfs, views, authentication, and
tests before editing. An `api/` directory does not imply FastAPI or DRF.
The bundled Django assets use plain views and `JsonResponse`; they do not
install DRF, generate serializers/viewsets, or supply a DRF exception handler
or schema generator. Add a dependency only through the project's approved
workflow, not as a side effect of an endpoint change.

Keep simple APIs in plain Django when explicit validation and responses are
enough. If DRF is already selected, reuse its conventions rather than adding
a parallel transport layer. Companion skill kit-api-contracts, reference
`SKILL.md`, owns wire compatibility, problem details, and release review.

DRF 3.18.3 supports Django 5.2, 6.0, and 6.1 in the verified 2026-11-24
research. That compatibility does not require changing the
[Django 5.2 LTS baseline](service-layout.md), nor does it make DRF part of the
generated service.

## Validation and serialization

- Plain Django: parse and validate input explicitly with forms, an existing
  schema library, or focused validation code; construct the intended
  `JsonResponse` fields. A return annotation neither validates response data
  nor generates an OpenAPI schema.
- DRF: input serializers validate through `is_valid()` and expose
  `validated_data`; output serializers define the representation. Use
  `Serializer` for explicit shapes or `ModelSerializer` for model-backed data.
  List public fields explicitly; do not use `fields = "__all__"` for a public
  API. Mark server-owned fields read-only and assign ownership/tenant values
  from the verified caller, not request data.
- Neither a DRF `Response` annotation nor a model annotation replaces a
  serializer. Keep database constraints as the final storage invariant;
  serializer validation alone cannot prevent concurrent conflicting writes.
- Test missing versus null values, partial updates, read-only fields, unknown
  inputs under the chosen policy, and related-object IDs outside the caller's
  scope. Never serialize model internals or validation input values in errors.

## Views, authorization, and querysets

Use function views or `APIView` for a small explicit operation; choose generic
views for standard model operations. Use viewsets and routers only when their
action grouping helps. A `ModelViewSet` exposes multiple CRUD actions by
default: restrict the actions and methods to the actual API contract. Routers
wire URLs; they do not authorize access.

For DRF, set authentication and permission policy explicitly globally or per
view; its default permission is `AllowAny`. Authentication identifies a
caller, not what they may access. DRF authentication runs during view
processing, so earlier Django middleware cannot rely on its authenticated
principal.

1. Filter `get_queryset()` by the verified tenant/owner and visibility rules
   before list, retrieve, update, or delete. Never accept an unverified tenant
   header as the authorization boundary.
2. Use object permissions as well as scoped lookups. Generic `get_object()`
   calls `check_object_permissions()`; a custom lookup must call it explicitly.
   List views do not automatically check object permissions on every row.
3. Creation has no existing object to check. Validate allowed ownership and
   related objects in serializer validation or `perform_create()` and assign
   server-owned values there. Apply equivalent rules to custom actions.
4. Bound queries and avoid N+1 serialization with `select_related()` and
   `prefetch_related()` as appropriate; verify query counts in endpoint tests.

## Sessions, bearer tokens, and errors

Keep Django CSRF protection for cookie/session-authenticated unsafe requests.
DRF `SessionAuthentication` enforces CSRF for authenticated session requests;
anonymous requests do not get that same check, so login views need explicit
CSRF protection. Do not exempt a session endpoint because it also accepts a
bearer token. A plain view exemption is appropriate only when authentication
verifies an explicit bearer header and never falls back to browser cookies.
CORS is not a replacement for CSRF protection.

Implement the chosen API error contract rather than assuming framework
defaults already satisfy it:

- Plain Django's `handler400/403/404/500` and `CSRF_FAILURE_VIEW` cover
  different rejection paths. Test with production error rendering
  (`DEBUG=False`); debug 404/500 pages are not the API contract. Method
  decorators such as `require_GET` return a 405 response directly; they do
  not invoke those handlers.
- DRF's default exception handler returns its own error shapes, not RFC 9457.
  Adapt expected exceptions and validation errors to the shared problem
  schema and media type. Responses returned directly from a view, middleware
  rejections, and Django errors outside the DRF view need their own coverage.
- Preserve `Allow` for 405, `WWW-Authenticate` for applicable 401 responses,
  and `Retry-After` when provided for throttling. DRF's unauthenticated 401
  versus 403 depends on the selected authentication class; do not assert 401
  for every unauthenticated session request.
- Keep unexpected 5xx bodies generic and exclude exception text, request
  content, credentials, and internal model details.

## Pagination, throttles, and schema

Select a bounded pagination policy explicitly; DRF pagination is not enabled
by default. Generic views/viewsets integrate the configured paginator;
`APIView` and function views must invoke pagination themselves. Match
page-number, limit/offset, or cursor pagination to client needs. Cursor
ordering must be stable and suitably unique; index the lookup/order fields
and document the response shape and maximum page size.

DRF throttles are optional application traffic policy, not a brute-force or
denial-of-service defense. The built-in cache throttles use non-atomic
operations and can admit extra requests under concurrency; a shared cache
avoids per-process counters but does not make those operations atomic. Strict
business quotas need an atomic shared decision at the layer with verified
identity; the edge remains the flood backstop. Follow companion prompt
kit-design-rate-limit.prompt, reference `kit-design-rate-limit.prompt.md`, for
policy ownership, failures, responses, and tests.

Choose one schema source. Plain Django needs a maintained description or an
explicitly chosen schema integration. DRF's built-in OpenAPI generation is
deprecated; its schema documentation recommends a third-party generator such
as drf-spectacular. Record the selected tool and supported OpenAPI version;
do not assume serializers alone publish a complete contract or that all
generators emit 3.1. Describe custom actions, auth, pagination, and errors,
then validate and diff the produced description.

## Verification and failure handling

Use [Django testing](testing.md) for real HTTP authentication, CSRF, error,
tenant-isolation, and query-budget cases. If a response differs from the
published contract, fix the boundary or approve a compatibility change;
do not merely edit the schema to hide a permission or serialization defect.

## Primary sources

- [Django 5.2 request and response objects](https://docs.djangoproject.com/en/5.2/ref/request-response/)
- [Django 5.2 view decorators](https://docs.djangoproject.com/en/5.2/topics/http/decorators/)
- [Django 5.2 error views](https://docs.djangoproject.com/en/5.2/ref/views/)
- [Django 5.2 CSRF protection](https://docs.djangoproject.com/en/5.2/ref/csrf/)
- [DRF release notes](https://www.django-rest-framework.org/community/release-notes/)
- [DRF serializers](https://www.django-rest-framework.org/api-guide/serializers/)
- [DRF generic views](https://www.django-rest-framework.org/api-guide/generic-views/)
- [DRF viewsets](https://www.django-rest-framework.org/api-guide/viewsets/)
- [DRF routers](https://www.django-rest-framework.org/api-guide/routers/)
- [DRF permissions](https://www.django-rest-framework.org/api-guide/permissions/)
- [DRF authentication](https://www.django-rest-framework.org/api-guide/authentication/)
- [DRF AJAX, CSRF, and CORS](https://www.django-rest-framework.org/topics/ajax-csrf-cors/)
- [DRF exceptions](https://www.django-rest-framework.org/api-guide/exceptions/)
- [DRF pagination](https://www.django-rest-framework.org/api-guide/pagination/)
- [DRF throttling](https://www.django-rest-framework.org/api-guide/throttling/)
- [DRF schemas](https://www.django-rest-framework.org/api-guide/schemas/)
