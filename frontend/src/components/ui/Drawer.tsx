// SPDX-License-Identifier: Apache-2.0
import { useRef, type ReactNode } from "react";

import { strings } from "../../i18n/strings";
import { useFocusTrap } from "./useFocusTrap";

/** Side panel overlay with focus trap, Escape-to-close and backdrop dismiss. */
export function Drawer({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title?: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  useFocusTrap(panelRef, open, onClose);

  if (!open) {
    return null;
  }

  return (
    <div
      className="ls-drawer-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={panelRef}
        className="ls-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={title ?? strings.ui.closeDrawer}
        tabIndex={-1}
      >
        <div className="ls-drawer__header">
          {title ? <h2 className="ls-drawer__title">{title}</h2> : null}
          <button
            className="ls-icon-button"
            type="button"
            aria-label={strings.ui.closeDrawer}
            onClick={onClose}
          >
            <span aria-hidden="true">×</span>
          </button>
        </div>
        <div className="ls-drawer__body">{children}</div>
      </div>
    </div>
  );
}
