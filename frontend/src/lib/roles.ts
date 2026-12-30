// SPDX-License-Identifier: Apache-2.0
import type { RoleCode } from "../api";
import { strings } from "../i18n/strings";

/** Human label for a role code (falls back to the raw code for unknown roles). */
export function roleLabel(roleCode: string): string {
  return strings.roles[roleCode as RoleCode] ?? roleCode;
}
