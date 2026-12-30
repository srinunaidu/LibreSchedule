// SPDX-License-Identifier: Apache-2.0
/** Absolute one-time invite/reset link and display helpers. */

export function tokenLink(kind: "invite" | "reset", token: string): string {
  const path = kind === "invite" ? "accept-invite" : "accept-reset";
  return `${window.location.origin}/${path}?token=${encodeURIComponent(token)}`;
}

export function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}
