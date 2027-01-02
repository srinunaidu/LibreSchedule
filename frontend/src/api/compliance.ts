// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { toResult, type ApiResult } from "./problems";

export type PermissionMatrixRole = {
  code: string;
  name: string;
  description: string | null;
};

export type PermissionCell = {
  cell: string;
  roles: string[];
};

export type PermissionMatrix = {
  roles: PermissionMatrixRole[];
  permissions: PermissionCell[];
};

async function rawGet(path: string): Promise<{ data?: any; error?: unknown; response: Response }> {
  const response = await fetch(path, { method: "GET", credentials: "same-origin" });
  const text = await response.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (response.ok) return { data, response };
  return { error: data, response };
}

export const complianceApi = {
  async permissionMatrix(): Promise<ApiResult<PermissionMatrix>> {
    return toResult((await rawGet("/api/v1/admin/permissions/matrix")) as any) as any;
  },

  async downloadPack(): Promise<void> {
    const res = await fetch("/api/v1/admin/compliance/pack", {
      method: "GET",
      credentials: "same-origin",
    });
    if (!res.ok) {
      const text = await res.text();
      let msg = "Compliance pack export failed";
      try {
        const j = JSON.parse(text);
        msg = j.detail || j.message || msg;
      } catch {
        /* ignore */
      }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    const cd = res.headers.get("content-disposition") || "";
    const m = cd.match(/filename="([^"]+)"/);
    a.download = m?.[1] || "openschedule-compliance.json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
};
