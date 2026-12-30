// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";

import { ForbiddenPage, NotFoundPage, ServerErrorPage } from "./ErrorPages";
import { strings } from "../i18n/strings";
import { renderWithProviders } from "../test/testUtils";

describe("error pages (AC-B03-11)", () => {
  it("renders the 403 page with permission copy", () => {
    renderWithProviders(<ForbiddenPage />);
    expect(screen.getByText("403")).toBeInTheDocument();
    expect(screen.getByText(strings.errors.forbiddenTitle)).toBeInTheDocument();
    expect(screen.getByText(strings.errors.forbiddenBody)).toBeInTheDocument();
  });

  it("renders the 404 page", () => {
    renderWithProviders(<NotFoundPage />);
    expect(screen.getByText("404")).toBeInTheDocument();
    expect(screen.getByText(strings.errors.notFoundTitle)).toBeInTheDocument();
  });

  it("renders the 500 page with only a reference id (no stack trace)", () => {
    renderWithProviders(<ServerErrorPage referenceId="req_abc123" />);
    expect(screen.getByText("500")).toBeInTheDocument();
    expect(screen.getByText(strings.errors.serverErrorTitle)).toBeInTheDocument();
    expect(screen.getByText("req_abc123")).toBeInTheDocument();
    // No raw error/stack leakage.
    expect(screen.queryByText(/at .+ \(/)).not.toBeInTheDocument();
    expect(screen.queryByText(/SQL/i)).not.toBeInTheDocument();
  });
});
