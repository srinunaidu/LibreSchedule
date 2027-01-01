// SPDX-License-Identifier: Apache-2.0
import { useId, useRef, type ReactNode } from "react";

import { strings } from "../i18n/strings";
import { useFocusTrap } from "./ui/useFocusTrap";

export function Modal({
  title,
  onClose,
  children,
  actions,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  actions?: ReactNode;
}) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useFocusTrap(dialogRef, true, onClose);

  return (
    <div
      className="ls-modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={dialogRef}
        className="ls-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
      >
        <h2 className="ls-modal__title" id={titleId}>
          {title}
        </h2>
        {children}
        <div className="ls-modal__actions">
          {actions ?? (
            <button className="ls-button ls-button--secondary" type="button" onClick={onClose}>
              {strings.common.close}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
