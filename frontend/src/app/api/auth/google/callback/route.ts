import { NextRequest, NextResponse } from "next/server";
import { API_URL, clientHeaders } from "@/lib/server/session";
import { appOrigin, flowCookie, linkCookie, googleCookieOptions, finishGoogle } from "@/lib/server/google";

export async function GET(request: NextRequest) {
  const origin = await appOrigin(request);
  function redirect(path: string) {
    const response = NextResponse.redirect(new URL(path, origin));
    response.cookies.set(flowCookie, "", { ...googleCookieOptions, maxAge: 0 });
    response.cookies.set(linkCookie, "", { ...googleCookieOptions, maxAge: 0 });
    response.headers.set("cache-control", "no-store");
    response.headers.set("referrer-policy", "no-referrer");
    return response;
  }
  const query = request.nextUrl.searchParams;
  try {
    const flow = JSON.parse(request.cookies.get(flowCookie)?.value || "null");
    if (!flow?.state || flow.expires <= Date.now() || flow.state !== query.get("state"))
      return redirect("/login?reason=EXPIRED");
    if (query.has("error")) return redirect("/login?reason=CANCELLED");
    const code = query.get("code");
    if (!code) return redirect("/login?reason=EXPIRED");
    const upstream = await fetch(`${API_URL}/v1/auth/google`, {
      method: "POST",
      headers: { ...clientHeaders(request), "content-type": "application/json" },
      cache: "no-store",
      body: JSON.stringify({ code, verifier: flow.verifier, nonce: flow.nonce }),
    });
    const body = await upstream.json();
    if (upstream.ok) return finishGoogle(redirect("/"), body);
    if (upstream.status === 409 && body.detail?.code === "LINK_REQUIRED") {
      const response = redirect("/login/link");
      response.cookies.set(linkCookie, body.detail.link_token, googleCookieOptions);
      return response;
    }
    return redirect("/login?reason=" + encodeURIComponent(body.detail?.code || "GOOGLE_INVALID"));
  } catch {
    return redirect("/login?reason=GOOGLE_INVALID");
  }
}
