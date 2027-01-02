// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { UsersListPage } from "./UsersListPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithProviders } from "../test/testUtils";
import type { User } from "../api";

const mocks = vi.hoisted(() => ({
  listUsers: vi.fn(),
  inviteUser: vi.fn(),
  resetPassword: vi.fn(),
  updateUser: vi.fn(),
  bulkUserActions: vi.fn(),
}));

vi.mock("../api/admin", () => ({
  adminApi: {
    bulkUserActions: mocks.bulkUserActions,
  },
}));

vi.mock("../api", () => ({
  api: {
    listUsers: mocks.listUsers,
    inviteUser: mocks.inviteUser,
    resetPassword: mocks.resetPassword,
    updateUser: mocks.updateUser,
  },
  ROLES: ["admin", "analyst", "ess"],
}));

function pageOf(users: User[], total = users.length) {
  return { ok: true, data: { items: users, total, page: 1, page_size: 50 }, status: 200 };
}

describe("UsersListPage (AC-B03-7)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows a loading state while fetching", () => {
    mocks.listUsers.mockReturnValue(new Promise(() => undefined));
    renderWithProviders(<UsersListPage />);
    expect(screen.getByText(strings.users.loading)).toBeInTheDocument();
  });

  it("shows an empty state when there are no users", async () => {
    mocks.listUsers.mockResolvedValue(pageOf([]));
    renderWithProviders(<UsersListPage />);
    expect(await screen.findByText(strings.users.empty)).toBeInTheDocument();
  });

  it("shows an error state with a retry action", async () => {
    mocks.listUsers.mockRejectedValue(new Error("boom"));
    renderWithProviders(<UsersListPage />);
    expect(await screen.findByText(strings.users.error)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: strings.common.retry })).toBeInTheDocument();
  });

  it("filters the loaded page by email/name search", async () => {
    const alice = makeUser({ id: 1, email: "alice@example.com", display_name: "Alice" });
    const bob = makeUser({ id: 2, email: "bob@example.com", display_name: "Bob", role_code: "ess" });
    mocks.listUsers.mockResolvedValue(pageOf([alice, bob]));

    renderWithProviders(<UsersListPage />);
    expect(await screen.findByText("alice@example.com")).toBeInTheDocument();
    expect(screen.getByText("bob@example.com")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(strings.users.searchPlaceholder), {
      target: { value: "alice" },
    });
    expect(screen.getByText("alice@example.com")).toBeInTheDocument();
    expect(screen.queryByText("bob@example.com")).not.toBeInTheDocument();
  });

  it("shows a no-match state when a filter matches nothing", async () => {
    const alice = makeUser({ id: 1, email: "alice@example.com" });
    mocks.listUsers.mockResolvedValue(pageOf([alice]));

    renderWithProviders(<UsersListPage />);
    await screen.findByText("alice@example.com");
    fireEvent.change(screen.getByLabelText(strings.users.searchPlaceholder), {
      target: { value: "does-not-exist" },
    });
    expect(await screen.findByText(strings.users.noMatch)).toBeInTheDocument();
  });

  it("applies a bulk activate action to selected users", async () => {
    const alice = makeUser({ id: 1, email: "alice@example.com", active: false });
    const bob = makeUser({ id: 2, email: "bob@example.com", active: false });
    mocks.listUsers.mockResolvedValue(pageOf([alice, bob]));
    mocks.bulkUserActions.mockResolvedValue({
      ok: true,
      status: 200,
      data: {
        action: "activate",
        results: [
          { user_id: 1, ok: true, error: null },
          { user_id: 2, ok: true, error: null },
        ],
      },
    });

    renderWithProviders(<UsersListPage />);
    await screen.findByText("alice@example.com");
    fireEvent.click(screen.getByLabelText(strings.users.selectAll));
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: strings.users.applyBulk }));
    await waitFor(() =>
      expect(mocks.bulkUserActions).toHaveBeenCalledWith({
        user_ids: [1, 2],
        action: "activate",
        role_code: undefined,
      }),
    );
    expect(await screen.findByText("Updated 2 user(s); 0 could not be updated.")).toBeInTheDocument();
  });
});
