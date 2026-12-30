// SPDX-License-Identifier: Apache-2.0
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { App } from "./App";

describe("App", () => {
  it("renders the LibreSchedule title as the page heading", () => {
    render(<App />);
    const heading = screen.getByRole("heading", { level: 1, name: "LibreSchedule" });
    expect(heading).toBeInTheDocument();
  });

  it("renders the pre-alpha subtitle", () => {
    render(<App />);
    expect(screen.getByText("Self-hosted workforce scheduling — pre-alpha")).toBeInTheDocument();
  });

  it("renders the version placeholder", () => {
    render(<App />);
    expect(screen.getByText("0.1.0-dev")).toBeInTheDocument();
  });
});
