// SPDX-License-Identifier: Apache-2.0
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes } from "react-router";

import { SignupPage } from "./SignupPage";
import { strings } from "../i18n/strings";
import { renderWithRouter } from "../test/testUtils";

const mocks = vi.hoisted(() => ({
  signup: vi.fn(),
}));

vi.mock("../api", async () => {
  const actual = await vi.importActual<typeof import("../api")>("../api");
  return {
    ...actual,
    api: {
      ...actual.api,
      signup: mocks.signup,
    },
  };
});

describe("SignupPage (B03a)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("submits and shows the received confirmation", async () => {
    mocks.signup.mockResolvedValue({
      ok: true,
      status: 202,
      data: { status: "received", request_id: 42 },
    });

    renderWithRouter(
      <Routes>
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/signup/received/:requestId" element={<div>received {strings.signupReceived.title}</div>} />
      </Routes>,
      { initialPath: "/signup", user: null },
    );

    fireEvent.change(await screen.findByLabelText(strings.signup.nameLabel), {
      target: { value: "Alex Example" },
    });
    fireEvent.change(screen.getByLabelText(strings.signup.emailLabel), {
      target: { value: "alex@example.com" },
    });
    fireEvent.change(screen.getByLabelText(strings.signup.passwordLabel), {
      target: { value: "long-enough-password" },
    });
    fireEvent.change(screen.getByLabelText(strings.signup.confirmPasswordLabel), {
      target: { value: "long-enough-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: strings.signup.submit }));

    expect(await screen.findByText(`received ${strings.signupReceived.title}`)).toBeInTheDocument();
    expect(mocks.signup).toHaveBeenCalledWith({
      email: "alex@example.com",
      display_name: "Alex Example",
      password: "long-enough-password",
    });
  });
});
