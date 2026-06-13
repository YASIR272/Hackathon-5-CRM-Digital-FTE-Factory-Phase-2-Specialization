import { NextResponse, type NextRequest } from "next/server";
import { CSRF_COOKIE, newCsrfToken } from "@/lib/csrf";

// Mints a CSRF cookie on the first navigation if none exists. The form
// (T031) reads it from document.cookie and echoes it back via the
// `x-csrf-token` header in the /api/submit POST (T032). The FastAPI
// backend (T034) then checks header == cookie.
export function middleware(req: NextRequest) {
  const res = NextResponse.next();
  if (!req.cookies.get(CSRF_COOKIE)) {
    res.cookies.set(CSRF_COOKIE, newCsrfToken(), {
      httpOnly: false, // form needs to read it from JS for the double-submit check
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax",
      path: "/",
      // Session cookie — rotated on every browser restart.
    });
  }
  return res;
}

export const config = {
  // Run on every public path that the form might be reached through, plus
  // the /api/submit handler so it always sees a paired cookie.
  matcher: ["/", "/support", "/api/submit"],
};
