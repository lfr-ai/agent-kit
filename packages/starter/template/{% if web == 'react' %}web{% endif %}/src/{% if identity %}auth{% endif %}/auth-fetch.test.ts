import { describe, expect, it, vi } from "vitest";
import { createAuthFetch } from "./auth-fetch";

// createAuthFetch receives its collaborators; keep MSAL out of the Node project.
vi.mock("@azure/msal-react", () => ({ useMsal: vi.fn() }));
vi.mock("./msal", () => ({ acquireAccessToken: vi.fn() }));

const APP = "https://app.example.test";
const API_URL = `${APP}/api/items`;
const HTTP_OK = 200;
const HTTP_UNAUTHORIZED = 401;

type Sent = Readonly<{ request: Request; body: string }>;
type Respond = (request: Request) => Response;
type NextToken = (forceRefresh: boolean) => Promise<string | null>;

const ok: Respond = () => new Response(null, { status: HTTP_OK });
const unauthorized: Respond = () => new Response(null, { status: HTTP_UNAUTHORIZED });

/** Rejects the stale token, as an API does once a token has expired. */
function rejectStale(request: Request): Response {
  const stale = request.headers.get("Authorization") === "Bearer stale";
  return stale ? unauthorized(request) : ok(request);
}

async function staleThenFresh(forceRefresh: boolean): Promise<string | null> {
  return forceRefresh ? "fresh" : "stale";
}

async function staleThenNone(forceRefresh: boolean): Promise<string | null> {
  return forceRefresh ? null : "stale";
}

async function staleThenFailure(forceRefresh: boolean): Promise<string | null> {
  if (forceRefresh) {
    throw new Error("refresh failed");
  }
  return "stale";
}

/** A fake network that records each request as a server would receive it. */
function network(respond: Respond = ok) {
  const sent: Sent[] = [];
  const fetchImpl: typeof fetch = async (input, init) => {
    const request = new Request(input, init);
    sent.push({ request, body: await request.clone().text() });
    return respond(request);
  };
  return { sent, fetchImpl };
}

function setup(next: NextToken, respond: Respond = ok) {
  const { sent, fetchImpl } = network(respond);
  const tokenCalls: boolean[] = [];
  const authFetch = createAuthFetch({
    allowedOrigins: [APP],
    getAccessToken: (forceRefresh) => {
      tokenCalls.push(forceRefresh);
      return next(forceRefresh);
    },
    fetchImpl,
  });
  return { authFetch, sent, tokenCalls };
}

function bearer(sent: Sent | undefined): string | null {
  return sent?.request.headers.get("Authorization") ?? null;
}

function nextTask(): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, 0));
}

describe("createAuthFetch", () => {
  it("attaches the token to an allowed origin without cookies", async () => {
    const { authFetch, sent, tokenCalls } = setup(async () => "fresh");

    const response = await authFetch(API_URL);

    expect(response.status).toBe(HTTP_OK);
    expect(tokenCalls).toEqual([false]);
    expect(sent).toHaveLength(1);
    expect(bearer(sent[0])).toBe("Bearer fresh");
    expect(sent[0]?.request.credentials).toBe("omit");
    // A followed redirect could carry the token to another origin.
    expect(sent[0]?.request.redirect).toBe("error");
  });

  it.each([
    "https://evil.example/api/items",
    "http://app.example.test/api/items",
    "https://app.example.test:8443/api/items",
    "https://api.app.example.test/api/items",
    "https://app.example.test.evil.example/api/items",
  ])("never sends a token to %s", async (url) => {
    const { authFetch, sent, tokenCalls } = setup(async () => "secret");

    await authFetch(url, { headers: { Authorization: "Bearer caller" } });

    expect(tokenCalls, "no token is acquired for other origins").toEqual([]);
    expect(sent).toHaveLength(1);
    expect(bearer(sent[0]), "a caller Authorization is stripped").toBeNull();
    expect(sent[0]?.request.credentials).toBe("omit");
    expect(sent[0]?.request.redirect).toBe("error");
  });

  it("returns a 401 from another origin without a refresh", async () => {
    const { authFetch, sent, tokenCalls } = setup(async () => "secret", unauthorized);

    const response = await authFetch("https://evil.example/api");

    expect(response.status).toBe(HTTP_UNAUTHORIZED);
    expect(tokenCalls).toEqual([]);
    expect(sent).toHaveLength(1);
  });

  it("keeps caller headers, method and body", async () => {
    const { authFetch, sent } = setup(async () => "fresh");

    await authFetch(API_URL, {
      method: "POST",
      body: "payload",
      headers: {
        Accept: "application/json",
        "Content-Type": "text/plain",
        "X-Request-Id": "request-1",
        Authorization: "Bearer caller",
      },
    });

    const headers = sent[0]?.request.headers;
    expect(sent[0]?.request.method).toBe("POST");
    expect(sent[0]?.body).toBe("payload");
    expect(headers?.get("Accept")).toBe("application/json");
    expect(headers?.get("Content-Type")).toBe("text/plain");
    expect(headers?.get("X-Request-Id")).toBe("request-1");
    expect(bearer(sent[0]), "the wrapper owns Authorization").toBe("Bearer fresh");
  });

  it("keeps the caller's abort signal", async () => {
    const { authFetch, sent } = setup(async () => "fresh");
    const controller = new AbortController();

    await authFetch(API_URL, { signal: controller.signal });
    const signal = sent[0]?.request.signal;
    expect(signal?.aborted).toBe(false);
    controller.abort();

    expect(signal?.aborted, "aborting the caller aborts the request").toBe(true);
  });

  it("sends no Authorization when the user has no token", async () => {
    const { authFetch, sent } = setup(async () => null);

    const response = await authFetch(API_URL);

    expect(response.status).toBe(HTTP_OK);
    expect(sent).toHaveLength(1);
    expect(bearer(sent[0])).toBeNull();
  });

  it("rejects without sending when token acquisition fails", async () => {
    const failure = new Error("token acquisition failed");
    const { authFetch, sent } = setup(() => Promise.reject(failure));

    await expect(authFetch(API_URL)).rejects.toBe(failure);
    expect(sent).toEqual([]);
  });

  it("refreshes after a 401 and retries once with the same body", async () => {
    const { authFetch, sent, tokenCalls } = setup(staleThenFresh, rejectStale);

    const response = await authFetch(API_URL, { method: "PUT", body: "payload" });

    expect(response.status).toBe(HTTP_OK);
    expect(tokenCalls).toEqual([false, true]);
    expect(sent.map(bearer)).toEqual(["Bearer stale", "Bearer fresh"]);
    expect(sent.map((request) => request.body)).toEqual(["payload", "payload"]);
  });

  it("retries at most once when the refreshed token is rejected", async () => {
    const { authFetch, sent, tokenCalls } = setup(staleThenFresh, unauthorized);

    const response = await authFetch(API_URL);

    expect(response.status).toBe(HTTP_UNAUTHORIZED);
    expect(tokenCalls).toEqual([false, true]);
    expect(sent.map(bearer)).toEqual(["Bearer stale", "Bearer fresh"]);
  });

  it.each([
    ["resolves null", staleThenNone],
    ["rejects", staleThenFailure],
  ])("returns the original 401 when the refresh %s", async (_case, next) => {
    const { authFetch, sent, tokenCalls } = setup(next, rejectStale);

    const response = await authFetch(API_URL);

    expect(response.status).toBe(HTTP_UNAUTHORIZED);
    expect(tokenCalls).toEqual([false, true]);
    expect(sent.map(bearer), "no retry without a token").toEqual(["Bearer stale"]);
  });

  it("shares one refresh between concurrent 401 responses", async () => {
    const gate = { open: (_token: string): void => undefined };
    const refreshed = new Promise<string>((resolve) => {
      gate.open = resolve;
    });
    const { authFetch, sent, tokenCalls } = setup(
      (forceRefresh) => (forceRefresh ? refreshed : Promise.resolve("stale")),
      rejectStale,
    );
    const urls = [`${APP}/api/a`, `${APP}/api/b`];

    const pending = Promise.all(urls.map((url) => authFetch(url)));
    // Both requests get their 401 and wait on the refresh before it completes.
    while (sent.length < urls.length) {
      await nextTask();
    }
    await nextTask();
    gate.open("fresh");
    const responses = await pending;

    expect(responses.map((response) => response.status)).toEqual([HTTP_OK, HTTP_OK]);
    expect(tokenCalls.filter((forceRefresh) => forceRefresh)).toHaveLength(1);
    const retried = sent.map(bearer).slice(urls.length);
    expect(retried).toEqual(["Bearer fresh", "Bearer fresh"]);
  });

  it("starts a new refresh after the previous one settled", async () => {
    const { authFetch, tokenCalls } = setup(staleThenFresh, rejectStale);

    await authFetch(API_URL);
    await authFetch(API_URL);

    expect(tokenCalls).toEqual([false, true, false, true]);
  });

  it("uses the global fetch at call time without a fetchImpl", async () => {
    const authFetch = createAuthFetch({
      allowedOrigins: [APP],
      getAccessToken: async () => "fresh",
    });
    const { sent, fetchImpl } = network();
    vi.stubGlobal("fetch", fetchImpl);

    await authFetch(API_URL);

    expect(bearer(sent[0])).toBe("Bearer fresh");
  });
});
