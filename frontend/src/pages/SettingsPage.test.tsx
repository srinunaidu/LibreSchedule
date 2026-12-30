// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";

import { SettingsPage } from "./SettingsPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  update: vi.fn(),
}));

vi.mock("../api/settings", () => ({
  settingsApi: {
    list: mocks.list,
    update: mocks.update,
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
});
