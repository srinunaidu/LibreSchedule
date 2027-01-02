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
    updateApplyLatest: vi.fn(async () => ({ ok: true, status: 200, data: null })),
    releaseNotes: vi.fn(async () => ({
      ok: true,
      status: 200,
      data: { repo: "srinunaidu/LibreSchedule", tag: "v1.0.0", name: "v1.0.0", body: "Notes", html_url: "https://example.com/r", published_at: "2026-12-30T00:00:00Z", status: "ok", error: null },
    })),
    runUpdateApply: vi.fn(async () => ({
      ok: true,
      status: 202,
      data: { id: 99, kind: "system_update", status: "queued", progress_pct: 0, progress_message: null, result: null, error: null, attempts: 0, max_attempts: 3, created_at: "2026-12-30T12:00:00Z", updated_at: "2026-12-30T12:00:00Z", started_at: null, finished_at: null },
    })),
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

  it("admin sees update-now confirmation and can trigger update", async () => {
    const { fireEvent } = await import("@testing-library/react");
    renderWithRouter(<SystemStatusPage />, { initialPath: "/system-status", user: makeUser({ role_code: "admin" }) });
    expect(await screen.findByRole("button", { name: "Update now" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Update now" }));
    expect(await screen.findByText("Confirm portal update")).toBeInTheDocument();
    expect(await screen.findByText("Notes")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Confirm update" }));
    await waitFor(() => expect(systemApi.runUpdateApply).toHaveBeenCalled());
  });

  it("non-admin has no update-now trigger control", async () => {
    renderWithRouter(<SystemStatusPage />, { initialPath: "/system-status", user: makeUser({ role_code: "analyst" }) });
    await waitFor(() => expect(screen.getByText("System status")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "Update now" })).not.toBeInTheDocument();
  });

  it("shows update status, release confirmation, and release notes after success", async () => {
    vi.mocked(systemApi.updateApplyLatest).mockResolvedValueOnce({
      ok: true,
      status: 200,
      data: {
        id: 101,
        kind: "system_update",
        status: "succeeded",
        progress_pct: 100,
        progress_message: "update succeeded",
        result: {
          before: { release: "v0.5.0-4-g1111111", git_sha: "1111111", version: "v0.5.0" },
          after: { release: "v0.5.0-5-g2222222", git_sha: "2222222", version: "v0.5.0" },
        },
        error: null,
        attempts: 1,
        max_attempts: 3,
        created_at: "2026-12-30T12:00:00Z",
        updated_at: "2026-12-30T12:01:00Z",
        started_at: "2026-12-30T12:00:05Z",
        finished_at: "2026-12-30T12:01:00Z",
      },
    });
    renderWithRouter(<SystemStatusPage />, {
      initialPath: "/system-status",
      user: makeUser({ role_code: "admin" }),
    });
    expect(await screen.findByText("Release confirmation")).toBeInTheDocument();
    expect(screen.getByText("v0.5.0-4-g1111111")).toBeInTheDocument();
    expect(screen.getByText("v0.5.0-5-g2222222")).toBeInTheDocument();
    expect(screen.getByText("1111111")).toBeInTheDocument();
    expect(screen.getByText("2222222")).toBeInTheDocument();
    expect(await screen.findByText("Notes")).toBeInTheDocument();
  });
});
