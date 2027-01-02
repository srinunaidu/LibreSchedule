// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { BackupsPage } from "./BackupsPage";
import { strings } from "../i18n/strings";
import { renderWithProviders } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  list: vi.fn(),
  create: vi.fn(),
  verify: vi.fn(),
  restorePreview: vi.fn(),
  restore: vi.fn(),
}));

vi.mock("../api/backups", () => ({
  backupsApi: {
    list: mocks.list,
    create: mocks.create,
    verify: mocks.verify,
    restorePreview: mocks.restorePreview,
    restore: mocks.restore,
    downloadUrl: (id: string, file: string) => `/api/v1/backups/${id}/download?file=${file}`,
  },
}));

const backup = {
  id: "20261230T120000Z",
  created_at: "2026-12-30T12:00:00Z",
  app_version: "1.0.0",
  db_revision: "0019_admin_features",
  checksum_status: "verified",
  total_size_bytes: 100,
  files: [{ name: "manifest.json", size_bytes: 10, sha256: "abc" }],
  row_counts: { users: 1 },
};

function preview(overrides: Record<string, unknown> = {}) {
  return {
    ok: true as const,
    status: 200,
    data: {
      backup_id: backup.id,
      backup,
      verification: {
        backup_id: backup.id,
        verified: true,
        checksum_status: "verified",
        missing_files: [],
        manifest_ok: true,
        files: [{ name: "manifest.json", size_bytes: 10 }],
      },
      current: {
        app_version: "1.0.0",
        db_revision: "0019_admin_features",
        maintenance_mode: true,
        row_counts: { users: 2 },
      },
      compatibility: {
        backup_db_revision: "0019_admin_features",
        current_db_revision: "0019_admin_features",
        revision_matches: true,
        backup_app_version: "1.0.0",
        current_app_version: "1.0.0",
        app_version_matches: true,
      },
      impact: {
        backup_row_counts: { users: 1 },
        current_row_counts: { users: 2 },
      },
      can_restore: true,
      requires: { maintenance_mode: true, confirmation_phrase: `RESTORE ${backup.id}` },
      warnings: ["Restoring replaces all current data."],
      ...overrides,
    },
  };
}

describe("BackupsPage restore workflow", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.list.mockResolvedValue({ ok: true, status: 200, data: { items: [backup] } });
    mocks.verify.mockResolvedValue({
      ok: true,
      status: 200,
      data: { backup_id: backup.id, verified: true, checksum_status: "verified" },
    });
    mocks.restore.mockResolvedValue({ ok: true, status: 202, data: { id: 9, kind: "backup_restore", status: "queued" } });
  });

  it("verifies, previews, and requires explicit confirmation before restoring", async () => {
    mocks.restorePreview.mockResolvedValue(preview());
    renderWithProviders(<BackupsPage />);

    expect(await screen.findByText(backup.id)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: strings.backupsPage.verifyAndPreview }));
    expect(await screen.findByText(/RESTORE 20261230T120000Z/)).toBeInTheDocument();
    await waitFor(() => expect(mocks.verify).toHaveBeenCalledWith(backup.id));
    expect(mocks.restorePreview).toHaveBeenCalledWith(backup.id);

    const restoreButton = screen.getByRole("button", { name: strings.backupsPage.restoreButton });
    expect(restoreButton).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/RESTORE 20261230T120000Z/), {
      target: { value: `RESTORE ${backup.id}` },
    });
    fireEvent.click(screen.getByLabelText(strings.backupsPage.acknowledgeLabel));
    expect(restoreButton).toBeEnabled();

    fireEvent.click(restoreButton);
    await waitFor(() =>
      expect(mocks.restore).toHaveBeenCalledWith(backup.id, {
        confirm_backup_id: backup.id,
        confirm_phrase: `RESTORE ${backup.id}`,
        acknowledge_data_loss: true,
      }),
    );
    expect(await screen.findByText(strings.backupsPage.restoreStarted)).toBeInTheDocument();
  });

  it("keeps restore disabled when maintenance mode is off", async () => {
    mocks.restorePreview.mockResolvedValue(
      preview({
        can_restore: false,
        current: {
          app_version: "1.0.0",
          db_revision: "0019_admin_features",
          maintenance_mode: false,
          row_counts: { users: 2 },
        },
      }),
    );
    renderWithProviders(<BackupsPage />);
    fireEvent.click(
      await screen.findByRole("button", { name: strings.backupsPage.verifyAndPreview }),
    );
    expect(await screen.findByText(strings.backupsPage.maintenanceOff)).toBeInTheDocument();
    expect(screen.getByText(strings.backupsPage.cannotRestore)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: strings.backupsPage.restoreButton })).toBeDisabled();
  });
});
