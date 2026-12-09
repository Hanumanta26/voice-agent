import { type NextRequest, NextResponse } from "next/server";

// Optimistic check only: no session cookie -> go to /login. The FastAPI backend
// still checks the token on every request, so this is not the security boundary.

export function proxy(request: NextRequest) {
  const hasSession = request.cookies.has("vap_refresh");
  const isLogin = request.nextUrl.pathname === "/login";

  const publicPages = ["/", "/login", "/login/link", "/demo", "/demo/call", "/privacy", "/terms"];
  if (!hasSession && !publicPages.includes(request.nextUrl.pathname) && !request.nextUrl.pathname.startsWith("/voices/")) {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  if (hasSession && isLogin) {
    return NextResponse.redirect(new URL("/", request.url));
  }
  const response = NextResponse.next();
  if (request.nextUrl.pathname === "/demo" && !request.cookies.has("vap_demo")) {
    response.cookies.set("vap_demo", crypto.randomUUID(), { httpOnly: true, sameSite: "lax", path: "/",
      secure: request.nextUrl.protocol === "https:", maxAge: 86400 });
  }
  return response;
}

export const config = {
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|ico)$).*)"],
};
