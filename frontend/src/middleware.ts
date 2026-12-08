import { NextResponse, type NextRequest } from "next/server";

// Fast path only: without a session cookie, protected areas redirect to /login. Whether the
// session is valid and the role matches is decided by the API (RoleShell asks /auth/me).
export function middleware(req: NextRequest) {
  if (!req.cookies.get("kt_session")) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = `?next=${encodeURIComponent(req.nextUrl.pathname)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = { matcher: ["/farmer/:path*", "/buyer/:path*", "/admin/:path*"] };
