# Route patterns for TanStack Router

The templates target TanStack Router v1 (`@tanstack/react-router`, the version
the toolkit starter pins) with code-based routes: `createRootRouteWithContext`,
`createRoute`, and `createRouter`, rendered by `RouterProvider`. File-based
routing generates the same route objects from files; check which style the
project uses before copying.

## Building blocks

| Piece | Template |
| --- | --- |
| Route tree, layout, auth redirect, lazy routes, defaults for errors and not-found | [router.tsx](../assets/router.tsx.template) |
| Route loader with id validation and cache-backed data | [order-detail.route.tsx](../assets/order-detail.route.tsx.template) |
| Error and not-found components for 401/403/404 and unexpected errors | [route-error-boundary.tsx](../assets/route-error-boundary.tsx.template) |
| Title and focus management after navigation | [route-focus.tsx](../assets/route-focus.tsx.template) |
| Search schema, update hook, safe return path | [search-params.ts](../assets/search-params.ts.template) |
| Memory-history tests for all of the above | [router.test.tsx](../assets/router.test.tsx.template) |

URL state and history rules are in [URL state and history](url-state-and-history.md).

## Route tree shape

```text
root (RootLayout, notFoundComponent)
├── / -> beforeLoad redirect to /orders
├── sign-in (validateSearch: safe returnTo)
└── pathless id "authenticated" (beforeLoad: session or redirect)
    ├── orders (validateSearch, stripSearchParams)
    └── orders/$orderId (loader)
router defaults: defaultErrorComponent, defaultNotFoundComponent
```

- Register error and not-found components as router defaults. A failing route
  renders its error component in place of its own content, so the root layout,
  navigation, and headers survive. The root route's error component is the last
  resort when the layout itself fails.
- Give routes with independent failure modes their own `errorComponent` so a
  failing detail panel does not blank the list beside it.
- Split route code with `.lazy(() => import(...))` and `createLazyRoute` in the
  lazy file. Keep `validateSearch`, `beforeLoad`, and `loader` in the critical
  route so data starts loading while the component chunk downloads.
- Children of a pathless layout get its id as a prefix (`/authenticated/orders`);
  `getRouteApi` takes that id, while links use the path (`/orders`).
- Register the router type (`declare module "@tanstack/react-router"`) so `Link`,
  `redirect`, and `getRouteApi` are checked against the real tree, and declare
  `StaticDataRouteOption` for `staticData.title`.

## Loaders

1. Validate params and search before requests. `validateSearch` takes the zod
   schema directly. Check path params at the start of the loader and
   `throw notFound()` for malformed ids, so they become a 404 without a network
   request. `params.parse` returning `false` to skip a route is documented as
   experimental, so the templates do not rely on it.
2. Fetch through the query cache: `context.queryClient.ensureQueryData(options)`
   returns cached data or fetches it, so the component's `useSuspenseQuery` with
   the same options renders immediately and still refreshes in the background.
   Set `defaultPreloadStaleTime: 0` so the router always calls the loader and the
   query cache decides freshness.
3. Map an API 404 to `throw notFound()`. Let 401, 403, and unexpected errors
   propagate; the error component reads `ApiError.status` to choose its copy.
4. Read data in components from the query, not loader return values, when the
   cache already holds it; pass the query client through router context.
5. Loaders receive `abortController`; pass its signal to direct fetches so
   abandoned navigations cancel. The query layer cancels its own requests.
6. Avoid waterfalls: `beforeLoad` runs serially from parent to child, loaders run
   in parallel. Keep slow work out of `beforeLoad`.

## Mutations

- Use query-library mutations and invalidate the affected query keys; call
  `router.invalidate()` only when loader output itself must be recomputed.
- Render validation errors from the API next to the fields; throw only for
  unexpected failures.
- Navigate after a successful create (`navigate({ to: "/orders/$orderId",
  params: { orderId }, replace: true })`) so a reload does not resubmit.

## Pending and error UI

- Global navigation progress: `useRouterState({ select: (state) => state.status
  === "pending" })` renders a polite status, not a full-page spinner. Add a
  route `pendingComponent` only where a page needs its own skeleton.
- Keep the previous page visible during navigation; the new page appears when
  its loaders finish.
- Error components focus their heading, explain what happened in plain words,
  offer a retry only when retrying can help (`router.invalidate()`, plus
  `useQueryErrorResetBoundary().reset()` for query errors), and always offer a
  way out (link home or back).
- Never render stack traces or raw server messages to users.

## Access control

- Route guards (`beforeLoad` with `throw redirect(...)`) are navigation aids.
  The API authorizes every request; a guard bypassed in devtools must reveal
  nothing.
- Redirect to sign-in with a `returnTo` that passes `safeReturnTo`: same-origin
  paths only, which prevents open redirects. Validate it again in the sign-in
  route's `validateSearch`.
- Hide navigation entries the user cannot use, but still handle 403 on direct
  visits.

## Navigation accessibility

- Links navigate (`<Link>`); buttons act. Never use a click handler on a `div`
  for navigation.
- `Link` sets `aria-current="page"` and `data-status="active"` on the active
  link automatically; use `activeOptions={{ exact: true }}` for links whose
  descendants should not mark them current.
- On route change, update `document.title` from `staticData.title` and move
  focus to the new page's `h1` (or `main`), as `RouteFocus` does. Do not move
  focus when only search params change.
- Provide a skip link to `main`. Enable `scrollRestoration: true` on the router.

## Hosting

- Single-page hosting needs a fallback that serves `index.html` for unknown paths
  while still returning real 404 status codes for missing static assets.
- If the app is served under a sub-path, set the router `basepath` and Vite
  `base` to the same value.
- Cache `index.html` with revalidation and hashed assets as immutable, so new
  deployments are picked up and lazy route chunks stay resolvable.

## Anti-patterns

| Anti-pattern | Problem | Replacement |
| --- | --- | --- |
| Fetch in `useEffect` inside route components | waterfalls, flashes of empty state | loader plus query cache |
| Raw `$orderId` passed straight to the API | crashes or requests for garbage ids | validate, then `notFound()` |
| Only a root error component | whole layout disappears on any error | `defaultErrorComponent` inside the layout |
| Guard component that renders `null` while checking auth | flicker, protected content flash | `beforeLoad` redirect before render |
| `navigate()` in render | loops and warnings | `beforeLoad` `redirect` or `<Navigate>` |
| `returnTo` used without validation | open redirect | `safeReturnTo` |
| `window.location.href = ...` for in-app links | full reload, state lost | `<Link>` / `navigate` |
| Unregistered router type | untyped links and search | `declare module` `Register` |

## Acceptance gates

- [ ] Direct load, reload, and back/forward work for every new route.
- [ ] Params and search params are schema-validated; malformed values make no
      request.
- [ ] 401/403/404 and unexpected errors render distinct, focused boundaries with
      appropriate recovery.
- [ ] Title and focus update on navigation; filters do not steal focus.
- [ ] Redirects preserve a validated return path; tests cover open-redirect input.
- [ ] Hosting fallback and base path verified in a built preview, reported
      separately from memory-history tests.

## Sources

- TanStack Router, code-based routing: <https://tanstack.com/router/latest/docs/framework/react/routing/code-based-routing>
- TanStack Router, path params and `params.parse`: <https://tanstack.com/router/latest/docs/framework/react/guide/path-params>
- TanStack Router, data loading and error handling: <https://tanstack.com/router/latest/docs/framework/react/guide/data-loading>
- TanStack Router, external data loading with TanStack Query: <https://tanstack.com/router/latest/docs/framework/react/guide/external-data-loading>
- TanStack Router, not-found errors: <https://tanstack.com/router/latest/docs/framework/react/guide/not-found-errors>
- TanStack Router, authenticated routes: <https://tanstack.com/router/latest/docs/framework/react/guide/authenticated-routes>
- TanStack Router, navigation and active links: <https://tanstack.com/router/latest/docs/framework/react/guide/navigation>
- TanStack Router, history types (`createMemoryHistory`): <https://tanstack.com/router/latest/docs/framework/react/guide/history-types>
- TanStack Router, router options (`basepath`): <https://tanstack.com/router/latest/docs/framework/react/api/router/RouterOptionsType>
- TanStack Query, `QueryClient` (`ensureQueryData`): <https://tanstack.com/query/latest/docs/framework/react/reference/classes/QueryClient>
- Vite, `base` option: <https://vite.dev/config/shared-options.html#base>
- WAI-ARIA Authoring Practices, landmarks: <https://www.w3.org/WAI/ARIA/apg/practices/landmark-regions/>
- OWASP, unvalidated redirects: <https://cheatsheetseries.owasp.org/cheatsheets/Unvalidated_Redirects_and_Forwards_Cheat_Sheet.html>
