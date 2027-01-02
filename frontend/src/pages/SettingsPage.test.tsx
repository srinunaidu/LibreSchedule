// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";

import { SettingsPage } from "./SettingsPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  update: vi.fn(),
  smtpStatus: vi.fn(),
  smtpTest: vi.fn(),
}));

vi.mock("../api/settings", () => ({
  settingsApi: {
    list: mocks.list,
    update: mocks.update,
  },
}));

vi.mock("../api/smtp", () => ({
  smtpApi: {
    status: mocks.smtpStatus,
    test: mocks.smtpTest,
  },
}));

const rows = [
  { key: "org", value: { name: "LibreSchedule", default_timezone: "UTC", brand_name: null }, is_default: true, updated_by: null, updated_at: null },
  { key: "workweek", value: { week_start: "mon", workdays: [1, 2, 3, 4, 5] }, is_default: true, updated_by: null, updated_at: null },
  { key: "schedule.defaults", value: { horizon_weeks: 4, publish_lead_days: 7, solver_time_cap_seconds: 60 }, is_default: true, updated_by: null, updated_at: null },
  { key: "forecast.defaults", value: { horizon_weeks: 4, method: "dow_trend" }, is_default: true, updated_by: null, updated_at: null },
  { key: "overtime.rules", value: { weekly_hours_threshold: "contracted", fixed_hours: null, daily_hours: null, seventh_day: false }, is_default: true, updated_by: null, updated_at: null },
  { key: "update_check", value: { enabled: false, repo: null }, is_default: true, updated_by: null, updated_at: null },
  { key: "backup", value: { retention_days: 30, path: null }, is_default: true, updated_by: null, updated_at: null },
];

describe("SettingsPage (B07)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.list.mockResolvedValue({ ok: true, status: 200, data: { items: rows } });
    mocks.smtpStatus.mockResolvedValue({
      ok: true,
      status: 200,
      data: { enabled: true, configured: false, host: "localhost", port: 587, from: "noreply@example.invalid", tls: true },
    });
  });

  it("renders settings sections and save buttons for admin", async () => {
    renderWithRouter(<SettingsPage />, { user: makeUser({ role_code: "admin" }) });
    expect(await screen.findByText(strings.settingsPage.title)).toBeInTheDocument();
    expect(await screen.findByText(strings.settingsPage.sections.org)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: strings.settingsPage.save }).length).toBeGreaterThan(0);
  });

  it("renders read-only for analyst", async () => {
    renderWithRouter(<SettingsPage />, { user: makeUser({ role_code: "analyst", email: "a@example.com" }) });
    expect(await screen.findByText(strings.settingsPage.sections.backup)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: strings.settingsPage.save })).not.toBeInTheDocument();
    expect(screen.getByText(strings.settingsPage.readOnly)).toBeInTheDocument();
  });

  it("shows SMTP status and sends test email (admin)", async () => {
    mocks.smtpTest.mockResolvedValue({ ok: true, status: 200, data: { status: "sent", detail: "sent" } });
    renderWithRouter(<SettingsPage />, { user: makeUser({ role_code: "admin" }) });
    expect(await screen.findByText(strings.settingsPage.smtp.title)).toBeInTheDocument();
    expect(await screen.findByText(strings.settingsPage.smtp.notConfigured)).toBeInTheDocument();
    expect(screen.getByText("localhost")).toBeInTheDocument();
    const input = screen.getByLabelText(strings.settingsPage.smtp.toLabel);
    fireEvent.change(input, { target: { value: "admin@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: strings.settingsPage.smtp.sendTest }));
    expect(await screen.findByText(strings.settingsPage.smtp.testSent)).toBeInTheDocument();
    expect(mocks.smtpTest).toHaveBeenCalledWith("admin@example.com");
  });

  it("shows SMTP test error (admin)", async () => {
    mocks.smtpTest.mockResolvedValue({
      ok: false,
      status: 502,
      error: { status: 502, detail: "SMTP test failed: SMTPConnectionError" },
    });
    renderWithRouter(<SettingsPage />, { user: makeUser({ role_code: "admin" }) });
    expect(await screen.findByText(strings.settingsPage.smtp.title)).toBeInTheDocument();
    const input = screen.getByLabelText(strings.settingsPage.smtp.toLabel);
    fireEvent.change(input, { target: { value: "admin@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: strings.settingsPage.smtp.sendTest }));
    expect(await screen.findByText("SMTP test failed: SMTPConnectionError")).toBeInTheDocument();
  });

  it("renders new v0.6 sections and enforces admin/analyst edit states", async () => {
    mocks.list.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        items: [
          ...rows,
          { key: "demand.defaults", value: { interval_minutes: 60, auto_generate_mode: "even_split" }, is_default: true, updated_by: null, updated_at: null },
          { key: "forecast.model_selection", value: { global_model_id: "dow_median_trend", sites: {}, teams: {} }, is_default: true, updated_by: null, updated_at: null },
          { key: "automation.defaults", value: { enabled_by_default: false, misfire_policy: "skip", default_timezone: null }, is_default: true, updated_by: null, updated_at: null },
          { key: "reports.defaults", value: { default_format: "csv", include_headers: true, default_timezone: null }, is_default: true, updated_by: null, updated_at: null },
        ],
      },
    });
    const { view } = renderWithRouter(<SettingsPage />, { user: makeUser({ role_code: "admin" }) });
    expect(await screen.findByText(strings.settingsPage.sections.demandDefaults)).toBeInTheDocument();
    expect(screen.getByText(strings.settingsPage.sections.automationDefaults)).toBeInTheDocument();
    expect(screen.getByText(strings.settingsPage.sections.reportsDefaults)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: strings.settingsPage.reset }).length).toBeGreaterThan(0);
    view.unmount();

    renderWithRouter(<SettingsPage />, { user: makeUser({ role_code: "analyst", email: "a@example.com" }) });
    expect(await screen.findByText(strings.settingsPage.sections.demandDefaults)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: strings.settingsPage.save })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: strings.settingsPage.reset })).not.toBeInTheDocument();
  });
});
