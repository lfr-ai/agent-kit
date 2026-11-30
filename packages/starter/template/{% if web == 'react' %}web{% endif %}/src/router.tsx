// Code-based routes. Add a page with createRoute and list it in the route tree;
// staticData.title names it in the document title.
import { createRootRoute, createRoute, createRouter } from "@tanstack/react-router";
import { AppShell } from "@/app-shell";
import { NotFoundPage, RouteErrorPage } from "@/pages/errors";
import { HomePage } from "@/pages/home";

const rootRoute = createRootRoute({ component: AppShell });

const homeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: HomePage,
  staticData: { title: "Home" },
});

const routeTree = rootRoute.addChildren([homeRoute]);

export const router = createRouter({
  routeTree,
  // Starts loading a route's code and data when its link is hovered or focused.
  defaultPreload: "intent",
  scrollRestoration: true,
  defaultNotFoundComponent: NotFoundPage,
  defaultErrorComponent: RouteErrorPage,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
  interface StaticDataRouteOption {
    title?: string;
  }
}
