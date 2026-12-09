import { NextRequest, NextResponse } from "next/server";
import { API_URL, clientHeaders } from "@/lib/server/session";
import { appOrigin, linkCookie, googleCookieOptions, finishGoogle } from "@/lib/server/google";

export async function POST(request: NextRequest) {
  const origin = await appOrigin(request);
  if (request.headers.get("origin") !== origin) return new Response(null, { status: 403 });
  const form = await request.formData();
  const token = request.cookies.get(linkCookie)?.value;
  if (!token) return NextResponse.redirect(new URL("/login?reason=EXPIRED", origin), 303);
  const upstream = await fetch(`${API_URL}/v1/auth/google/link`, {
    method: "POST",
    headers: { ...clientHeaders(request), "content-type": "application/json" },
    cache: "no-store",
    body: JSON.stringify({ link_token: token, password: form.get("password") }),
  });
  const body = await upstream.json();
  if (!upstream.ok) {
    const reason =
      body.detail?.code ||
      (upstream.status === 423 ? "LOCKED" : upstream.status === 429 ? "RATE_LIMIT" : "PASSWORD");
    return NextResponse.redirect(new URL("/login/link?reason=" + encodeURIComponent(reason), origin), 303);
  }
  const response = finishGoogle(NextResponse.redirect(new URL("/", origin), 303), body);
  response.cookies.set(linkCookie, "", { ...googleCookieOptions, maxAge: 0 });
  return response;
}
