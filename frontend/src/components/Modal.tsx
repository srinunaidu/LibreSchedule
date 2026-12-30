// SPDX-License-Identifier: Apache-2.0
import { useEffect, type ReactNode } from "react";

import { strings } from "../i18n/strings";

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
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="ls-modal-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="ls-modal" role="dialog" aria-modal="true" aria-labelledby="ls-modal-title">
        <h2 className="ls-modal__title" id="ls-modal-title">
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
