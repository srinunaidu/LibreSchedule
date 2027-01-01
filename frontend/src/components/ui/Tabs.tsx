// SPDX-License-Identifier: Apache-2.0
import { useRef, type KeyboardEvent } from "react";

export interface TabItem {
  id: string;
  label: string;
}

/** Accessible tab strip with arrow-key navigation. */
export function Tabs({
  tabs,
  active,
  onChange,
  label,
}: {
  tabs: TabItem[];
  active: string;
  onChange: (id: string) => void;
  label: string;
}) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const index = tabs.findIndex((tab) => tab.id === active);
    if (index < 0) {
      return;
    }
    let next = index;
    if (event.key === "ArrowRight") {
      next = (index + 1) % tabs.length;
    } else if (event.key === "ArrowLeft") {
      next = (index - 1 + tabs.length) % tabs.length;
    } else if (event.key === "Home") {
      next = 0;
    } else if (event.key === "End") {
      next = tabs.length - 1;
    } else {
      return;
    }
    event.preventDefault();
    const tab = tabs[next];
    onChange(tab.id);
    refs.current[next]?.focus();
  }

  return (
    <div className="ls-tabs" role="tablist" aria-label={label} onKeyDown={onKeyDown}>
      {tabs.map((tab, index) => {
        const selected = tab.id === active;
        return (
          <button
            key={tab.id}
            ref={(el) => {
              refs.current[index] = el;
            }}
            className={selected ? "ls-tabs__tab ls-tabs__tab--active" : "ls-tabs__tab"}
            type="button"
            role="tab"
            id={`ls-tab-${tab.id}`}
            aria-selected={selected}
            aria-controls={`ls-tabpanel-${tab.id}`}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(tab.id)}
          >
            {tab.label}
          </button>
        );
      })}
    </div>
  );
}
