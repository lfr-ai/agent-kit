// Microsoft Entra sign-in with MSAL: authorization code flow with PKCE through
// full-page redirects. The client ID and authority come from the runtime
// configuration; a single-page app has no client secret.
import {
  InteractionRequiredAuthError,
  type IPublicClientApplication,
  PublicClientApplication,
  type RedirectRequest,
} from "@azure/msal-browser";
import type { RuntimeConfig } from "@/runtime-config";

/** Signs in with consent to read the user's profile and photo from Microsoft Graph. */
export const LOGIN_REQUEST: RedirectRequest = { scopes: ["User.Read"] };
// The redirect bridge page; register its full URL as the app registration's SPA redirect URI.
const REDIRECT_PATH = "/redirect.html";

export async function createMsal(
  auth: RuntimeConfig["auth"],
): Promise<IPublicClientApplication> {
  const redirectUri = new URL(REDIRECT_PATH, window.location.origin).href;
  const msal = new PublicClientApplication({
    auth: {
      clientId: auth.clientId,
      authority: auth.authority,
      redirectUri,
      postLogoutRedirectUri: redirectUri,
    },
    // MSAL's default sessionStorage cache keeps tokens in this tab and ends with it.
  });
  await msal.initialize();
  // Completes a returning sign-in; a failed or abandoned one leaves the user signed out.
  const result = await msal.handleRedirectPromise().catch(() => {
    console.warn("Sign-in did not complete", { code: "sign_in_failed" });
    return null;
  });
  msal.setActiveAccount(
    result?.account ?? msal.getActiveAccount() ?? msal.getAllAccounts()[0] ?? null,
  );
  return msal;
}

/**
 * Returns an access token for `scopes`. When sign-in or consent is needed, it
 * starts a redirect and resolves null; other failures reject.
 */
export async function acquireAccessToken(
  msal: IPublicClientApplication,
  scopes: readonly string[],
  forceRefresh: boolean,
): Promise<string | null> {
  const account = msal.getActiveAccount();
  if (account === null) {
    return null;
  }
  try {
    const result = await msal.acquireTokenSilent({
      scopes: [...scopes],
      account,
      forceRefresh,
    });
    return result.accessToken;
  } catch (error) {
    if (!(error instanceof InteractionRequiredAuthError)) {
      throw error;
    }
    await msal.acquireTokenRedirect({ scopes: [...scopes], account });
    return null;
  }
}
