// Runs on redirect.html only: hands the sign-in or sign-out response back to the app.
import { broadcastResponseToMainFrame } from "@azure/msal-browser/redirect-bridge";

broadcastResponseToMainFrame().catch(() => {
  // The response URL can carry an authorization code, so log a fixed code only.
  console.error("Sign-in response could not reach the app", {
    code: "redirect_bridge_failed",
  });
});
