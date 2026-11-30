// Fetch wrapper for the app's own API: sends the Microsoft Entra access token
// only to trusted origins, refreshes it once for concurrent 401 responses, and
// retries each request at most once. Use it only with APIs that reject
// unauthorized unsafe requests before any side effect.
import { useMsal } from "@azure/msal-react";
import { useMemo } from "react";
import { acquireAccessToken } from "./msal";

export type AuthFetchOptions = Readonly<{
  /** Origins that may receive the token, for example window.location.origin. */
  allowedOrigins: readonly string[];
  /** Resolves a token, or null when the user must sign in again. */
  getAccessToken: (forceRefresh: boolean) => Promise<string | null>;
  fetchImpl?: typeof fetch;
}>;

const HTTP_UNAUTHORIZED = 401;

export function createAuthFetch(options: AuthFetchOptions): typeof fetch {
  // Resolve the global per call so test stubs installed later still apply.
  const baseFetch: typeof fetch =
    options.fetchImpl ?? ((input, init) => globalThis.fetch(input, init));
  let refresh: Promise<string | null> | null = null;

  // Single flight: every 401 that arrives during a refresh waits for the same token.
  function refreshOnce(): Promise<string | null> {
    refresh ??= options
      .getAccessToken(true)
      .catch(() => null)
      .finally(() => {
        refresh = null;
      });
    return refresh;
  }

  function send(request: Request, token: string | null): Promise<Response> {
    const headers = new Headers(request.headers);
    // Only this wrapper sets the token, so untrusted origins never receive one.
    headers.delete("Authorization");
    if (token !== null) {
      headers.set("Authorization", `Bearer ${token}`);
    }
    // The token replaces cookies, and a followed redirect could leak it elsewhere.
    return baseFetch(request, { headers, credentials: "omit", redirect: "error" });
  }

  return async (input, init) => {
    const request = new Request(input, init);
    if (!options.allowedOrigins.includes(new URL(request.url).origin)) {
      return send(request, null);
    }
    // A request body can be read once; keep a copy for the single retry.
    const retry = request.clone();
    const response = await send(request, await options.getAccessToken(false));
    if (response.status !== HTTP_UNAUTHORIZED) {
      return response;
    }
    const token = await refreshOnce();
    return token === null ? response : send(retry, token);
  };
}

/**
 * Fetch for the app's same-origin API with tokens for `scopes`, for example
 * [getRuntimeConfig().auth.apiScope]. Pass an array that keeps its identity.
 */
export function useAuthFetch(scopes: readonly string[]): typeof fetch {
  const { instance } = useMsal();
  return useMemo(
    () =>
      createAuthFetch({
        allowedOrigins: [window.location.origin],
        getAccessToken: (forceRefresh) =>
          acquireAccessToken(instance, scopes, forceRefresh),
      }),
    [instance, scopes],
  );
}
