// SPDX-License-Identifier: Apache-2.0
/**
 * Global "session ended" hook. The API layer notifies this handler whenever a
 * request comes back 401 `unauthenticated` (session missing/expired/revoked).
 * `AuthProvider` registers a handler that only acts when a user was previously
 * signed in, so the boot-time `GET /auth/me` 401 (not signed in yet) is ignored.
 */

let handler: (() => void) | null = null;

export function setUnauthorizedHandler(fn: (() => void) | null): void {
  handler = fn;
}

export function notifyUnauthorized(): void {
  handler?.();
}
