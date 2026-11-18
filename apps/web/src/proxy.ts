import { type NextRequest, NextResponse } from "next/server";

// Optimistic check only: no session cookie -> go to /login. The FastAPI backend
// still checks the token on every request, so this is not the security boundary.

export function proxy(request: NextRequest) {
  const hasSession = request.cookies.has("vap_refresh");
  const isLogin = request.nextUrl.pathname === "/login";

  if (!hasSession && !isLogin) {
    return NextResponse.redirect(new URL("/login", request.url));
  }
  if (hasSession && isLogin) {
    return NextResponse.redirect(new URL("/", request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|ico)$).*)"],
};
