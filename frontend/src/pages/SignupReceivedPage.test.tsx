// SPDX-License-Identifier: Apache-2.0
import { describe, expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";

import { SignupReceivedPage } from "./SignupReceivedPage";
import { strings } from "../i18n/strings";
import { renderWithRouter } from "../test/testUtils";

describe("SignupReceivedPage", () => {
  it("shows the reference, email note, and Discord invite", async () => {
    renderWithRouter(
      <Routes>
        <Route path="/signup/received/:requestId" element={<SignupReceivedPage />} />
      </Routes>,
      { initialPath: "/signup/received/42", user: null },
    );

    expect(await screen.findByText(strings.signupReceived.heading)).toBeInTheDocument();
    expect(screen.getByText("42")).toBeInTheDocument();
    expect(screen.getByText(strings.signupReceived.emailNote)).toBeInTheDocument();
    const discordLink = screen.getByRole("link", { name: strings.signupReceived.discordLink });
    expect(discordLink).toHaveAttribute("href", strings.signupReceived.discordUrl);
    expect(discordLink).toHaveAttribute("rel", "noopener noreferrer");
  });
});
