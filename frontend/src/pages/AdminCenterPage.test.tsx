// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { AdminCenterPage } from "./AdminCenterPage";
import { strings } from "../i18n/strings";
import { renderWithProviders } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  overview: vi.fn(),
  dataQuality: vi.fn(),
  listJobs: vi.fn(),
  listAnnouncements: vi.fn(),
  runtime: vi.fn(),
  listSessions: vi.fn(),
  createAnnouncement: vi.fn(),
  archiveAnnouncement: vi.fn(),
  updateRuntime: vi.fn(),
  retryJob: vi.fn(),
  cancelJob: vi.fn(),
  revokeSession: vi.fn(),
  revokeUserSessions: vi.fn(),
  unlockUser: vi.fn(),
}));

vi.mock("../api/admin", () => ({
  adminApi: {
    ...mocks,
    exportUrl: (type: string, format: string) => `/api/v1/admin/exports/${type}?format=${format}`,
  },
  EXPORT_TYPES: ["holidays", "employees"],
}));

const runtimeValue = {
  maintenance_mode: false,
  maintenance_message: null,
  imports_enabled: true,
  portal_updates_enabled: true,
  swaps_enabled: true,
  reports_export_enabled: true,
};

const job = {
  id: 7,
  kind: "backup",
  status: "failed",
  progress_pct: 20,
  progress_message: null,
  error: "boom",
  attempts: 3,
  max_attempts: 3,
  created_at: "2027-01-02T00:00:00Z",
  started_at: null,
  finished_at: null,
};

describe("AdminCenterPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.overview.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        users_active: 2,
        employees: 500,
        sites: 1,
        published_schedules: 2,
        open_shifts: 1,
        failed_jobs: 1,
        queued_jobs: 1,
        running_jobs: 0,
        last_backup: null,
        checked_at: "2027-01-02T00:00:00Z",
      },
    });
    mocks.dataQuality.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        employees_without_team: 0,
        employees_without_skills: 0,
        employees_without_availability: 0,
        employees_without_pattern: 0,
        sites_without_teams: 0,
        sites_without_shift_blocks: 0,
        missing_demand_days_next_2_weeks: 1,
        stale_draft_schedules: 0,
        failed_jobs: 1,
        checked_at: "2027-01-02T00:00:00Z",
      },
    });
    mocks.listJobs.mockResolvedValue({ ok: true, status: 200, data: { items: [job], total: 1 } });
    mocks.listAnnouncements.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        items: [
          {
            id: 1,
            title: "Maintenance notice",
            body: "Tonight",
            severity: "info",
            audience_role: null,
            site_id: null,
            team_id: null,
            starts_at: null,
            ends_at: null,
            created_by: 1,
            archived_at: null,
            created_at: "2027-01-02T00:00:00Z",
            updated_at: "2027-01-02T00:00:00Z",
          },
        ],
        total: 1,
      },
    });
    mocks.runtime.mockResolvedValue({ ok: true, status: 200, data: runtimeValue });
    mocks.listSessions.mockResolvedValue({ ok: true, status: 200, data: { items: [], total: 0 } });
    mocks.createAnnouncement.mockResolvedValue({ ok: true, status: 201, data: {} });
    mocks.updateRuntime.mockResolvedValue({ ok: true, status: 200, data: runtimeValue });
    mocks.retryJob.mockResolvedValue({ ok: true, status: 200, data: job });
  });

  it("renders overview, data quality, jobs, announcements, runtime, and exports", async () => {
    renderWithProviders(<AdminCenterPage />);
    expect(await screen.findByText("500")).toBeInTheDocument();
    expect(screen.getByText("Maintenance notice")).toBeInTheDocument();
    expect(screen.getByText("boom")).toBeInTheDocument();
    // Export links for both types are rendered
    expect(screen.getAllByRole("link", { name: strings.adminCenter.downloadCsv })).toHaveLength(2);
    expect(screen.getAllByRole("link", { name: strings.adminCenter.downloadXlsx })).toHaveLength(2);
  });

  it("retries a failed job and saves runtime/maintenance controls", async () => {
    renderWithProviders(<AdminCenterPage />);
    await screen.findByText("boom");
    fireEvent.click(screen.getByRole("button", { name: strings.adminCenter.retry }));
    await waitFor(() => expect(mocks.retryJob).toHaveBeenCalledWith(7));

    fireEvent.click(screen.getByLabelText(strings.adminCenter.maintenanceMode));
    fireEvent.click(screen.getByRole("button", { name: strings.adminCenter.saveRuntime }));
    await waitFor(() => expect(mocks.updateRuntime).toHaveBeenCalledTimes(1));
    expect(mocks.updateRuntime.mock.calls[0][0].maintenance_mode).toBe(true);
  });

  it("creates an announcement with title, body, severity, and audience", async () => {
    renderWithProviders(<AdminCenterPage />);
    await screen.findByText("500");
    fireEvent.change(screen.getByLabelText(strings.adminCenter.announcementTitle), {
      target: { value: "All hands" },
    });
    fireEvent.change(screen.getByLabelText(strings.adminCenter.announcementBody), {
      target: { value: "Town hall" },
    });
    fireEvent.change(screen.getByLabelText(strings.adminCenter.announcementSeverity), {
      target: { value: "warning" },
    });
    fireEvent.change(screen.getByLabelText(strings.adminCenter.announcementAudience), {
      target: { value: "ess" },
    });
    fireEvent.click(screen.getByRole("button", { name: strings.adminCenter.createAnnouncement }));
    await waitFor(() =>
      expect(mocks.createAnnouncement).toHaveBeenCalledWith({
        title: "All hands",
        body: "Town hall",
        severity: "warning",
        audience_role: "ess",
      }),
    );
  });
});
