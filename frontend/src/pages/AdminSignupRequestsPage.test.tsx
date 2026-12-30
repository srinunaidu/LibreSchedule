// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { AdminSignupRequestsPage } from "./AdminSignupRequestsPage";
import { strings } from "../i18n/strings";
import { renderWithProviders } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  listSignupRequests: vi.fn(),
  approveSignupRequest: vi.fn(),
  rejectSignupRequest: vi.fn(),
}));

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return {
    ...actual,
    api: {
      ...actual.api,
      listSignupRequests: mocks.listSignupRequests,
      approveSignupRequest: mocks.approveSignupRequest,
      rejectSignupRequest: mocks.rejectSignupRequest,
    },
  };
});

const pendingRow = {
  id: 7,
  email: "new@example.com",
  display_name: "New Person",
  status: "pending",
  requested_at: "2026-12-30T10:00:00Z",
  reviewed_at: null,
  reviewed_by: null,
  review_reason: null,
  resolved_user_id: null,
};

function page(items: unknown[]) {
  return { ok: true, status: 200, data: { items, total: items.length, page: 1, page_size: 100 } };
}

describe("AdminSignupRequestsPage (B03a)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders requests and approves with selected role", async () => {
    mocks.listSignupRequests.mockResolvedValue(page([pendingRow]));
    mocks.approveSignupRequest.mockResolvedValue({ ok: true, status: 200, data: { ...pendingRow, status: "approved" } });

    renderWithProviders(<AdminSignupRequestsPage />);

    expect(await screen.findByText("new@example.com")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: strings.signupRequests.approve }));
    expect(await screen.findByText(strings.signupRequests.approveTitle)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(strings.signupRequests.roleLabel), { target: { value: "analyst" } });
    fireEvent.click(screen.getByRole("button", { name: strings.signupRequests.confirmApprove }));

    await waitFor(() => {
      expect(mocks.approveSignupRequest).toHaveBeenCalledWith(7, { role_code: "analyst" });
    });
  });

  it("rejects with a reason", async () => {
    mocks.listSignupRequests.mockResolvedValue(page([pendingRow]));
    mocks.rejectSignupRequest.mockResolvedValue({ ok: true, status: 200, data: { ...pendingRow, status: "rejected" } });

    renderWithProviders(<AdminSignupRequestsPage />);
    expect(await screen.findByText("new@example.com")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: strings.signupRequests.reject }));
    expect(await screen.findByText(strings.signupRequests.rejectTitle)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText(strings.signupRequests.reasonLabel), { target: { value: "Not eligible" } });
    fireEvent.click(screen.getByRole("button", { name: strings.signupRequests.confirmReject }));

    await waitFor(() => {
      expect(mocks.rejectSignupRequest).toHaveBeenCalledWith(7, { review_reason: "Not eligible" });
    });
  });
});
