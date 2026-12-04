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

async function forward(request: NextRequest, path: string[], body: ArrayBuffer | undefined, token?: string) {
  const url = `${API_URL}/${path.map(encodeURIComponent).join("/")}${request.nextUrl.search}`;
  const headers = new Headers(clientHeaders(request));
  const contentType = request.headers.get("content-type");
  if (contentType) headers.set("content-type", contentType);
  if (token) headers.set("authorization", `Bearer ${token}`);
  return fetch(url, { method: request.method, headers, body, cache: "no-store" });
}

async function handle(request: NextRequest, ctx: Ctx) {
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
  if (refreshed) {
    response.cookies.set(ACCESS_COOKIE, refreshed.access_token, accessCookieOptions);
    response.cookies.set(REFRESH_COOKIE, refreshed.refresh_token, refreshCookieOptions);
  }
  return response;
}

export { handle as GET, handle as POST, handle as PATCH, handle as PUT, handle as DELETE };
