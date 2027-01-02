// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";

import { ForecastPage } from "./ForecastPage";
import { strings } from "../i18n/strings";
import { makeUser, renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  listOrg: vi.fn(),
  listRuns: vi.fn(),
  listModels: vi.fn(),
  getRun: vi.fn(),
  createRun: vi.fn(),
  cancelRun: vi.fn(),
  listForecasts: vi.fn(),
  listEvaluations: vi.fn(),
  listOverrides: vi.fn(),
  upsertOverride: vi.fn(),
  deleteOverride: vi.fn(),
}));

vi.mock("../api/org", () => ({
  orgApi: { list: mocks.listOrg },
}));

vi.mock("../api/forecasts", () => ({
  forecastsApi: {
    listRuns: mocks.listRuns,
    listModels: mocks.listModels,
    getRun: mocks.getRun,
    createRun: mocks.createRun,
    cancelRun: mocks.cancelRun,
    listForecasts: mocks.listForecasts,
    listEvaluations: mocks.listEvaluations,
    listOverrides: mocks.listOverrides,
    upsertOverride: mocks.upsertOverride,
    deleteOverride: mocks.deleteOverride,
  },
}));

describe("ForecastPage (B15)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.listOrg.mockResolvedValue({ ok: true, status: 200, data: { items: [{ id: 1, name: "Main" }], total: 1, page: 1, page_size: 200 } });
    mocks.listModels.mockResolvedValue({ ok: true, status: 200, data: { items: [{ model_id: "dow_median_trend", name: "Day-of-week median + damped trend", description: "desc", min_history: 8, supports_intervals: false, supports_p10_p90: true, engine_version: "b15-dow-trend-v1" }] } });
    mocks.listRuns.mockResolvedValue({
      ok: true, status: 200,
      data: { items: [{ id: 7, site_id: 1, horizon_start: "2026-01-01", horizon_end: "2026-01-28", method: "dow_trend", params: {}, status: "succeeded", wmape: 0.1, mae: 1.2, bias: -0.2, created_by: 1, created_at: "2026-01-01T00:00:00Z", finished_at: "2026-01-01T00:01:00Z", job_id: 99 }], total: 1, page: 1, page_size: 50 },
    });
    mocks.listForecasts.mockResolvedValue({ ok: true, status: 200, data: { items: [
      { id: 1, run_id: 7, team_id: 1, job_role_id: 2, shift_block_id: 3, date: "2026-01-01", required_headcount: 5, p10: 3, p90: 7, method: "dow_trend", override_id: null, effective_required_headcount: 5, is_override: false, override_reason: null }
    ], total: 1, page: 1, page_size: 200 } });
    mocks.listEvaluations.mockResolvedValue({ ok: true, status: 200, data: { items: [
      { id: 1, run_id: 7, team_id: 1, job_role_id: 2, shift_block_id: 3, eval_date: "2025-12-20", predicted: 4.5, actual: 5, abs_error: 0.5 }
    ], total: 1, page: 1, page_size: 200 } });
    mocks.listOverrides.mockResolvedValue({ ok: true, status: 200, data: { items: [], total: 0, page: 1, page_size: 200 } });
  });

  it("renders run history and forecast rows", async () => {
    renderWithRouter(<ForecastPage />, {
      initialPath: "/forecast",
      user: makeUser({ role_code: "admin" }),
    });

    await waitFor(() => expect(screen.getByText(strings.forecast.title)).toBeInTheDocument());
    expect(await screen.findByText("succeeded")).toBeInTheDocument();
    expect(screen.getByText(strings.forecast.chartTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.forecast.accuracyTitle)).toBeInTheDocument();
  });
});
