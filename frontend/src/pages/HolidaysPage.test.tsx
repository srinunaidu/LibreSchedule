// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";

import { HolidaysPage } from "./HolidaysPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  listSites: vi.fn(),
  listHolidays: vi.fn(),
  createHoliday: vi.fn(),
  updateHoliday: vi.fn(),
  removeHoliday: vi.fn(),
}));

vi.mock("../api/org", () => ({
  orgApi: { list: mocks.listSites },
}));

vi.mock("../api/holidays", () => ({
  holidaysApi: {
    list: mocks.listHolidays,
    create: mocks.createHoliday,
    update: mocks.updateHoliday,
    remove: mocks.removeHoliday,
  },
}));

describe("HolidaysPage (B07)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listSites.mockResolvedValue({
      ok: true,
      status: 200,
      data: { items: [{ id: 1, name: "Main", code: "MAIN" }], total: 1, page: 1, page_size: 100 },
    });
    mocks.listHolidays.mockResolvedValue({
      ok: true,
      status: 200,
      data: { items: [{ id: 10, site_id: 1, date: "2026-12-25", name: "Christmas", created_at: "2026-01-01T00:00:00Z", updated_at: "2026-01-01T00:00:00Z" }], total: 1, page: 1, page_size: 100 },
    });
  });

  it("renders holidays and admin controls for admin", async () => {
    renderWithRouter(<HolidaysPage />, { user: makeUser({ role_code: "admin" }) });
    expect(await screen.findByText(strings.holidays.title)).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByText("Christmas")).toBeInTheDocument();
    }, { timeout: 3000 });
    expect(screen.getByRole("button", { name: strings.holidays.add })).toBeInTheDocument();
  });

  it("renders read-only for analyst", async () => {
    renderWithRouter(<HolidaysPage />, { user: makeUser({ role_code: "analyst", email: "a@example.com" }) });
    await waitFor(() => {
      expect(screen.getByText("Christmas")).toBeInTheDocument();
    }, { timeout: 3000 });
    expect(screen.queryByRole("button", { name: strings.holidays.add })).not.toBeInTheDocument();
    expect(screen.getByText(strings.holidays.readOnly)).toBeInTheDocument();
  });
});
