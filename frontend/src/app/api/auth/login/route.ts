import { NextResponse } from "next/server";

import {
  ACCESS_COOKIE,
  API_URL,
  REFRESH_COOKIE,
  accessCookieOptions,
  clientHeaders,
  refreshCookieOptions,
  type TokenPair,
} from "@/lib/server/session";

export async function POST(request: Request) {
  const body = await request.text();
  const res = await fetch(`${API_URL}/v1/auth/login`, {
    method: "POST",
    headers: { ...clientHeaders(request), "content-type": "application/json" },
    body,
    cache: "no-store",
  });
  if (!res.ok) {
    return new NextResponse(await res.text(), {
      status: res.status,
      headers: { "content-type": "application/json" },
    });
  }
  const tokens = (await res.json()) as TokenPair;
  const response = NextResponse.json({ ok: true });
  response.cookies.set(ACCESS_COOKIE, tokens.access_token, accessCookieOptions);
  response.cookies.set(REFRESH_COOKIE, tokens.refresh_token, refreshCookieOptions);
  return response;
}
