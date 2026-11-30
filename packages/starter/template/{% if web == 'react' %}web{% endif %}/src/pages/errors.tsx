// Fallback pages that render inside the app shell.
import { type ErrorComponentProps, Link } from "@tanstack/react-router";
import type { ReactElement } from "react";

export function NotFoundPage(): ReactElement {
  return (
    <>
      <h1>Page not found</h1>
      <p>The address may be mistyped, or the page may have moved.</p>
      <Link to="/">Go to the home page</Link>
    </>
  );
}

export function RouteErrorPage({ reset }: ErrorComponentProps): ReactElement {
  return (
    <>
      <h1>Something went wrong</h1>
      <p>This page could not be shown. Try again, or come back later.</p>
      <button type="button" className="button" onClick={reset}>
        Try again
      </button>
    </>
  );
}
