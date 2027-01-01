// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";

import { Modal } from "../Modal";
import { Badge, Button, Card, StatCard, Tabs, ToastProvider, useToast } from ".";
import { strings } from "../../i18n/strings";
import { renderWithProviders } from "../../test/testUtils";

describe("UI primitives", () => {
  it("renders Button, Card, StatCard and Badge", () => {
    renderWithProviders(
      <div>
        <Button variant="secondary" size="sm" onClick={() => undefined}>
          {strings.common.save}
        </Button>
        <Card title={strings.dashboard.quickActions}>
          <p>{strings.dashboard.subtitle}</p>
        </Card>
        <StatCard label={strings.dashboard.statUsers} value={5} hint={strings.dashboard.statHintUsers} />
        <Badge tone="success">{strings.common.active}</Badge>
      </div>,
    );
    expect(screen.getByRole("button", { name: strings.common.save })).toHaveClass(
      "ls-button",
      "ls-button--secondary",
      "ls-button--sm",
    );
    expect(screen.getByRole("heading", { name: strings.dashboard.quickActions })).toBeInTheDocument();
    expect(screen.getByText("5")).toBeInTheDocument();
    expect(screen.getByText(strings.common.active)).toHaveClass("ls-badge", "ls-badge--success");
  });

  it("Tabs supports arrow-key navigation", () => {
    function Harness() {
      const [active, setActive] = useState("one");
      return (
        <Tabs
          label={strings.dashboard.quickActions}
          active={active}
          onChange={setActive}
          tabs={[
            { id: "one", label: strings.nav.dashboard },
            { id: "two", label: strings.nav.users },
          ]}
        />
      );
    }
    renderWithProviders(<Harness />);
    const first = screen.getByRole("tab", { name: strings.nav.dashboard });
    const second = screen.getByRole("tab", { name: strings.nav.users });
    expect(first).toHaveAttribute("aria-selected", "true");
    first.focus();
    fireEvent.keyDown(first, { key: "ArrowRight" });
    expect(second).toHaveAttribute("aria-selected", "true");
    expect(second).toHaveFocus();
  });

  it("ToastProvider announces messages in a live region", async () => {
    function Trigger() {
      const { notify } = useToast();
      return (
        <button type="button" onClick={() => notify(strings.holidays.saved, "success")}>
          {strings.common.submit}
        </button>
      );
    }
    renderWithProviders(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: strings.common.submit }));
    expect(await screen.findByText(strings.holidays.saved)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: strings.ui.dismiss }));
    await waitFor(() => expect(screen.queryByText(strings.holidays.saved)).not.toBeInTheDocument());
  });

  it("Modal traps focus, closes on Escape and restores focus", async () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <div>
          <button type="button" onClick={() => setOpen(true)}>
            {strings.common.apply}
          </button>
          {open ? (
            <Modal title={strings.holidays.edit} onClose={() => setOpen(false)}>
              <button type="button">{strings.common.save}</button>
            </Modal>
          ) : null}
        </div>
      );
    }
    renderWithProviders(<Harness />);
    const trigger = screen.getByRole("button", { name: strings.common.apply });
    trigger.focus();
    fireEvent.click(trigger);

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveAttribute("aria-modal", "true");
    await waitFor(() => expect(dialog.contains(document.activeElement)).toBe(true));

    // Only two focusable controls: Save (first) and the default Close action (last).
    const save = screen.getByRole("button", { name: strings.common.save });
    const close = screen.getByRole("button", { name: strings.common.close });
    save.focus();
    fireEvent.keyDown(document, { key: "Tab", shiftKey: true });
    expect(close).toHaveFocus();
    fireEvent.keyDown(close, { key: "Tab" });
    expect(save).toHaveFocus();

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(trigger).toHaveFocus();
  });
});
