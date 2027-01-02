// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";

import { AnnouncementBanner } from "./AnnouncementBanner";
import { strings } from "../i18n/strings";
import { renderWithProviders } from "../test/testUtils";

const mocks = vi.hoisted(() => ({ meAnnouncements: vi.fn() }));

vi.mock("../api/admin", () => ({
  adminApi: { meAnnouncements: mocks.meAnnouncements },
}));

describe("AnnouncementBanner", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows active announcements and lets the user dismiss them", async () => {
    mocks.meAnnouncements.mockResolvedValue({
      ok: true,
      status: 200,
      data: [
        {
          id: 3,
          title: "Payroll cutoff",
          body: "Submit hours by Friday",
          severity: "warning",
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
    });
    renderWithProviders(<AnnouncementBanner />);
    expect(await screen.findByText("Payroll cutoff")).toBeInTheDocument();
    expect(screen.getByText("Submit hours by Friday")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: strings.announcements.dismiss }));
    expect(screen.queryByText("Payroll cutoff")).not.toBeInTheDocument();
  });

  it("renders nothing when the endpoint fails", async () => {
    mocks.meAnnouncements.mockResolvedValue({
      ok: false,
      status: 500,
      error: { detail: "nope" },
    });
    const { view } = renderWithProviders(<AnnouncementBanner />);
    await Promise.resolve();
    expect(view.container).toBeEmptyDOMElement();
  });
});
