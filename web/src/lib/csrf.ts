// CSRF double-submit cookie helper — pairs with T034's FastAPI endpoint,
// which checks that the `x-csrf-token` header matches the `crm_csrf` cookie
// on every POST.
//
// Rotation: a fresh token is minted whenever the layout renders without
// one (server component reads the request cookies; if absent, sets a new
// one in the response). The client form reads the token from
// `document.cookie` and echoes it back in the header on submit.

import { randomBytes } from "node:crypto";

export const CSRF_COOKIE = "crm_csrf";
export const CSRF_HEADER = "x-csrf-token";

export function newCsrfToken(): string {
  // 32-byte random, URL-safe base64. Plenty of entropy (~256 bits) and
  // no characters that need escaping in a cookie value.
  return randomBytes(32).toString("base64url");
}
