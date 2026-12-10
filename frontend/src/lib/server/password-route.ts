import { type NextRequest, NextResponse } from "next/server";

import {
  ACCESS_COOKIE,
  API_URL,
  REFRESH_COOKIE,
  accessCookieOptions,
  clientHeaders,
  refreshCookieOptions,
  refreshTokens,
  type TokenPair,
} from "@/lib/server/session";

// Changing or setting a password ends every other session, so the API answers with fresh tokens for this one.
// They go straight into the httpOnly cookies, like at sign-in.

async function call(request: Request, path: string, body: string, token: string | undefined) {
  return fetch(`${API_URL}${path}`, {
    method: "POST",
    headers: {
      ...clientHeaders(request),
      "content-type": "application/json",
      ...(token ? { authorization: `Bearer ${token}` } : {}),
    },
    body,
    cache: "no-store",
  });
}

export async function forwardPasswordUpdate(request: NextRequest, path: string) {
  const body = await request.text();
  let res = await call(request, path, body, request.cookies.get(ACCESS_COOKIE)?.value);
  const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
  if (res.status === 401 && refresh) {
    const refreshed = await refreshTokens(refresh);
    if (refreshed) res = await call(request, path, body, refreshed.access_token);
  }
  if (!res.ok) {
    return new NextResponse(await res.text(), { status: res.status, headers: { "content-type": "application/json" } });
  }
  const tokens = (await res.json()) as TokenPair;
  const response = NextResponse.json({ ok: true });
  response.cookies.set(ACCESS_COOKIE, tokens.access_token, accessCookieOptions);
  response.cookies.set(REFRESH_COOKIE, tokens.refresh_token, refreshCookieOptions);
  return response;
}
