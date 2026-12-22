import { type NextRequest, NextResponse } from "next/server";

import {
  ACCESS_COOKIE,
  API_URL,
  REFRESH_COOKIE,
  accessCookieOptions,
  clientHeaders,
  refreshCookieOptions,
  refreshTokens,
} from "@/lib/server/session";

// Forwards /api/backend/<path> to the FastAPI service with the user's access token.
// On a 401 it refreshes the tokens once, retries, and updates the cookies.

type Ctx = { params: Promise<{ path: string[] }> };

// Longest an API call may take. Generous, because creating an agent with AI waits on a model; anything slower than
// this is a stuck server, and the page should say so instead of showing "Loading…" forever.
const UPSTREAM_TIMEOUT_MS = 90_000;

function isRecording(request: NextRequest, path: string[]) {
  return request.method === "GET" && path.length === 6 && path[0] === "v1" &&
    path[1] === "orgs" && path[3] === "calls" && path[5] === "recording";
}

async function forward(request: NextRequest, path: string[], body: ArrayBuffer | undefined, token?: string) {
  const url = `${API_URL}/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  const headers = new Headers(clientHeaders(request));
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  if (isRecording(request, path)) {
    // Range offsets refer to uncompressed WAV bytes.
    headers.set("accept-encoding", "identity");
    const range = request.headers.get("range");
    if (range) headers.set("range", range);
  }
  if (token) headers.set("authorization", `Bearer ${token}`);
  return fetch(url, {
    method: request.method,
    headers,
    body,
    cache: "no-store",
    // Stop when the browser gives up (closed tab, navigated away) or when the API takes too long.
    signal: AbortSignal.any([request.signal, AbortSignal.timeout(UPSTREAM_TIMEOUT_MS)]),
  });
}

async function handle(request: NextRequest, ctx: Ctx) {
  try {
    return await proxy(request, ctx);
  } catch (err) {
    // The API is down, unreachable or too slow. Answer in the API's own error shape, so the page can show the message.
    const timedOut = err instanceof DOMException && err.name === "TimeoutError";
    return NextResponse.json(
      { detail: timedOut ? "The server took too long to answer. Try again." : "Can't reach the server. Try again in a moment." },
      { status: timedOut ? 504 : 502 },
    );
  }
}

async function proxy(request: NextRequest, ctx: Ctx) {
  const { path } = await ctx.params;
  const hasBody = !["GET", "HEAD"].includes(request.method);
  const body = hasBody ? await request.arrayBuffer() : undefined;

  let access = request.cookies.get(ACCESS_COOKIE)?.value;
  const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
  let refreshed: { access_token: string; refresh_token: string } | null = null;

  let upstream = await forward(request, path, body, access);
  if (upstream.status === 401 && refresh) {
    refreshed = await refreshTokens(refresh);
    if (refreshed) {
      access = refreshed.access_token;
      upstream = await forward(request, path, body, access);
    }
  }

  const response = new NextResponse(upstream.status === 204 ? null : upstream.body, {
    status: upstream.status,
    headers: { "content-type": upstream.headers.get("content-type") ?? "application/json" },
  });
  if (isRecording(request, path)) {
    response.headers.set("cache-control", "private, no-store");
    for (const name of ["accept-ranges", "content-range", "content-length"]) {
      const value = upstream.headers.get(name);
      if (value && !upstream.headers.has("content-encoding")) response.headers.set(name, value);
    }
  }
  if (refreshed) {
    response.cookies.set(ACCESS_COOKIE, refreshed.access_token, accessCookieOptions);
    response.cookies.set(REFRESH_COOKIE, refreshed.refresh_token, refreshCookieOptions);
  }
  return response;
}

export { handle as GET, handle as POST, handle as PATCH, handle as PUT, handle as DELETE };
