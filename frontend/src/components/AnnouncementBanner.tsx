// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";

import { adminApi, type Announcement } from "../api/admin";
import { strings } from "../i18n/strings";

const STORAGE_KEY = "ls.announcements.dismissed";

function readDismissed(): Set<number> {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    if (Array.isArray(parsed)) {
      return new Set(parsed.filter((value): value is number => Number.isInteger(value)));
    }
  } catch {
    // Ignore storage failures; dismissals remain in-memory.
  }
  return new Set();
}

function announceTone(severity: Announcement["severity"]): "info" | "warning" | "error" {
  if (severity === "critical") return "error";
  if (severity === "warning") return "warning";
  return "info";
}

export function AnnouncementBanner() {
  const [items, setItems] = useState<Announcement[]>([]);
  const [dismissed, setDismissed] = useState<Set<number>>(readDismissed);

  useEffect(() => {
    let cancelled = false;
    void adminApi
      .meAnnouncements()
      .then((res) => {
        if (!cancelled && res.ok) setItems(res.data);
      })
      .catch(() => {
        // Announcements are non-critical; ignore load failures.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const visible = items.filter((item) => !dismissed.has(item.id));
  if (visible.length === 0) return null;

  function dismiss(id: number) {
    setDismissed((prev) => {
      const next = new Set(prev);
      next.add(id);
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify(Array.from(next)));
      } catch {
        // Storage may be unavailable; dismissal still applies for this mount.
      }
      return next;
    });
  }

  return (
    <div className="ls-page-stack" role="region" aria-label={strings.announcements.regionLabel}>
      {visible.map((item) => (
        <div
          key={item.id}
          className={`ls-alert ls-alert--${announceTone(item.severity)} ls-flex-row`}
          role={item.severity === "critical" ? "alert" : "status"}
        >
          <div>
            <strong>{item.title}</strong>
            <p>{item.body}</p>
          </div>
          <button
            className="ls-button ls-button--ghost ls-button--sm"
            type="button"
            aria-label={strings.announcements.dismiss}
            onClick={() => dismiss(item.id)}
          >
            ×
          </button>
        </div>
      ))}
    </div>
  );
}
