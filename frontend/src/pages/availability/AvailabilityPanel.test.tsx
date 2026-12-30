// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { AvailabilityPanel } from "./AvailabilityPanel";
import { EssAvailabilityPage } from "../EssAvailabilityPage";
import { strings } from "../../i18n/strings";
import { makeUser, renderWithRouter } from "../../test/testUtils";

const mocks = vi.hoisted(() => ({
  listMyRules: vi.fn(),
  listMyOverrides: vi.fn(),
  createMyRule: vi.fn(),
  createMyOverride: vi.fn(),
  listRules: vi.fn(),
  listOverrides: vi.fn(),
  createRule: vi.fn(),
}));

vi.mock("../../api/availability", () => ({
  availabilityApi: {
    listMyRules: mocks.listMyRules,
    listMyOverrides: mocks.listMyOverrides,
    createMyRule: mocks.createMyRule,
    createMyOverride: mocks.createMyOverride,
    updateMyRule: vi.fn(),
    deleteMyRule: vi.fn(),
    updateMyOverride: vi.fn(),
    deleteMyOverride: vi.fn(),
    listRules: mocks.listRules,
    listOverrides: mocks.listOverrides,
    createRule: mocks.createRule,
    updateRule: vi.fn(),
    deleteRule: vi.fn(),
    createOverride: vi.fn(),
    updateOverride: vi.fn(),
    deleteOverride: vi.fn(),
  },
}));

describe("Availability (B08)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listMyRules.mockResolvedValue({ ok: true, status: 200, data: [] });
    mocks.listMyOverrides.mockResolvedValue({ ok: true, status: 200, data: [] });
    mocks.listRules.mockResolvedValue({ ok: true, status: 200, data: [
      { id: 1, employee_id: 5, weekday: 1, kind: "available", start_time: "09:00:00", end_time: "17:00:00" },
    ] });
    mocks.listOverrides.mockResolvedValue({ ok: true, status: 200, data: [] });
    mocks.createMyRule.mockResolvedValue({ ok: true, status: 201, data: { id: 2 } });
  });

  it("renders ESS availability page and allows add rule", async () => {
    renderWithRouter(<EssAvailabilityPage />, { user: makeUser({ role_code: "ess" }) });
    expect(await screen.findByText(strings.availability.selfTitle)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText(strings.availability.noRules)).toBeInTheDocument());
    fireEvent.click(screen.getByRole("button", { name: strings.availability.addRule }));
    await waitFor(() => expect(mocks.createMyRule).toHaveBeenCalled());
  });

  it("renders admin on-behalf manage controls", async () => {
    renderWithRouter(<AvailabilityPanel mode={{ kind: "onbehalf", employeeId: 5, canCreateDelete: true, canEdit: true }} />, { user: makeUser({ role_code: "admin" }) });
    await waitFor(() => expect(screen.getByText("09:00:00–17:00:00")).toBeInTheDocument());
    expect(screen.getByRole("button", { name: strings.availability.addRule })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: strings.availability.delete }).length).toBeGreaterThan(0);
  });

  it("renders analyst read+edit (no create/delete)", async () => {
    renderWithRouter(<AvailabilityPanel mode={{ kind: "onbehalf", employeeId: 5, canCreateDelete: false, canEdit: true }} />, { user: makeUser({ role_code: "analyst", email: "analyst@example.com" }) });
    await waitFor(() => expect(screen.getByText("09:00:00–17:00:00")).toBeInTheDocument());
    expect(screen.queryByRole("button", { name: strings.availability.addRule })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: strings.availability.delete })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: strings.availability.edit })).toBeInTheDocument();
    expect(screen.getByText(strings.availability.readOnly)).toBeInTheDocument();
  });

  it("shows error state on load failure", async () => {
    mocks.listMyRules.mockResolvedValue({ ok: false, status: 403, error: { detail: "Forbidden" } });
    renderWithRouter(<EssAvailabilityPage />, { user: makeUser({ role_code: "ess" }) });
    await waitFor(() => expect(screen.getByText(strings.availability.loadError)).toBeInTheDocument());
  });
});
