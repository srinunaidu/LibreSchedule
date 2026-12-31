// SPDX-License-Identifier: Apache-2.0
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { makeUser, renderWithRouter } from "../test/testUtils";
import { ImportsPage } from "./ImportsPage";

vi.mock("../api/imports", () => ({
  IMPORT_TYPES: ["sites", "teams", "users"],
  importsApi: {
    list: vi.fn(async () => ({ ok: true, status: 200, data: { items: [], total: 0, page: 1, page_size: 50 } })),
    get: vi.fn(),
    upload: vi.fn(),
    setType: vi.fn(),
    setMapping: vi.fn(),
    validate: vi.fn(),
    dryRun: vi.fn(),
    commit: vi.fn(),
    cancel: vi.fn(),
    rows: vi.fn(),
    errorsCsvUrl: (id: number) => `/api/v1/imports/${id}/errors.csv`,
    originalUrl: (id: number) => `/api/v1/imports/${id}/file`,
    templateUrl: (type: string, fmt: string) => `/api/v1/imports/templates/${type}?format=${fmt}`,
  },
}));

describe("ImportsPage", () => {
  it("renders import center", async () => {
    renderWithRouter(<ImportsPage />, { initialPath: "/imports", user: makeUser({ role_code: "admin" }) });
    await waitFor(() => expect(screen.getByRole("heading", { name: "Imports" })).toBeInTheDocument());
    expect(screen.getByText("Import center")).toBeInTheDocument();
    expect(screen.getByText("No import batches yet.")).toBeInTheDocument();
  });
});
