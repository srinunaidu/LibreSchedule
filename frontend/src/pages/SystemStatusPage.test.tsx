// SPDX-License-Identifier: Apache-2.0
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { systemApi } from "../api/system";
import { makeUser, renderWithRouter } from "../test/testUtils";
import { SystemStatusPage } from "./SystemStatusPage";

vi.mock("../api/system", () => ({
  systemApi: {
    status: vi.fn(async () => ({
      ok: true,
      status: 200,
      data: {
        version: "0.0.0+dev",
        git_sha: "abc123",
        db: { reachable: true, migration_current: "0010_time_off", migration_head: "0010_time_off", at_head: true },
        worker: { last_heartbeat_at: "2026-12-30T12:00:00Z", age_seconds: 5, healthy: true },
        queue: { queued: 0, running: 0, failed: 0, cancelled: 0, succeeded: 1 },
        last_backup: null,
        update_check: { enabled: true, repo: "srinunaidu/LibreSchedule", latest: "v1.0.0", current: "0.0.0+dev", checked_at: "2026-12-30T12:00:00Z", compare_url: "https://example.com", status: "ok", last_error: null },
      },
    })),
    runUpdateCheck: vi.fn(),
    updateCheck: vi.fn(),
  },
}));

describe("SystemStatusPage", () => {
  it("renders system status cards", async () => {
    renderWithRouter(<SystemStatusPage />, { initialPath: "/system-status", user: makeUser({ role_code: "admin" }) });
    await waitFor(() => expect(screen.getByText("System status")).toBeInTheDocument());
    expect(screen.getAllByText("0.0.0+dev").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Healthy").length).toBeGreaterThan(0);
  });

  it("shows a clear no-releases state when no release is published", async () => {
    vi.mocked(systemApi.status).mockResolvedValueOnce({
      ok: true,
      status: 200,
      data: {
        version: "0.0.0+dev",
        git_sha: "abc123",
        db: { reachable: true, migration_current: "0010_time_off", migration_head: "0010_time_off", at_head: true },
        worker: { last_heartbeat_at: "2026-12-30T12:00:00Z", age_seconds: 5, healthy: true },
        queue: { queued: 0, running: 0, failed: 0, cancelled: 0, succeeded: 1 },
        last_backup: null,
        update_check: {
          enabled: true,
          repo: "srinunaidu/LibreSchedule",
          latest: null,
          current: "0.0.0+dev",
          checked_at: "2026-12-30T12:00:00Z",
          compare_url: "https://github.com/srinunaidu/LibreSchedule/releases",
          status: "ok",
          last_error: null,
        },
      },
    });
    renderWithRouter(<SystemStatusPage />, { initialPath: "/system-status", user: makeUser({ role_code: "admin" }) });
    expect(await screen.findByText("No releases published yet")).toBeInTheDocument();
    expect(screen.getByText("View releases")).toBeInTheDocument();
  });
});
