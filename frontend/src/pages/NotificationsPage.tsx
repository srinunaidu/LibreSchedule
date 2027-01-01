// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";

import { notificationsApi, type NotificationItem } from "../api/notifications";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

export function NotificationsPage() {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    const res = await notificationsApi.list({ unread_only: unreadOnly, limit: 50 });
    if (res.ok) {
      setItems(res.data.items);
      setError(null);
    } else if (!silent) {
      setError(res.error.detail ?? strings.notifications.loadError);
    } else {
      // poll errors non-blocking
      setError(null);
    }
    if (!silent) setLoading(false);
  }, [unreadOnly]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const t = window.setInterval(() => {
      void load(true);
    }, 30000);
    return () => window.clearInterval(t);
  }, [load]);

  async function markRead(id: number) {
    setBusy(true);
    const res = await notificationsApi.markRead(id);
    setBusy(false);
    if (res.ok) {
      setItems((prev) => prev.map((n) => (n.id === id ? res.data : n)));
    }
  }

  async function markAll() {
    setBusy(true);
    const res = await notificationsApi.markAllRead();
    setBusy(false);
    if (res.ok) void load();
  }

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.notifications.title} description={strings.notifications.subtitle} />

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}

      <section className="ls-panel">
        <div className="ls-panel__header" style={{ gap: 8, flexWrap: "wrap" }}>
          <div style={{ display: "flex", gap: 8 }}>
            <button
              type="button"
              className={`ls-button ${!unreadOnly ? "ls-button--primary" : "ls-button--secondary"}`}
              onClick={() => setUnreadOnly(false)}
            >
              {strings.notifications.all}
            </button>
            <button
              type="button"
              className={`ls-button ${unreadOnly ? "ls-button--primary" : "ls-button--secondary"}`}
              onClick={() => setUnreadOnly(true)}
            >
              {strings.notifications.unreadOnly}
            </button>
          </div>
          <button type="button" className="ls-button ls-button--secondary" onClick={() => void markAll()} disabled={busy}>
            {strings.notifications.markAllRead}
          </button>
        </div>

        {loading ? (
          <LoadingState label={strings.common.loading} />
        ) : items.length === 0 ? (
          <div className="ls-empty">
            <h3 className="ls-panel__title">{strings.notifications.emptyTitle}</h3>
            <p className="ls-empty__message">{strings.notifications.emptyBody}</p>
          </div>
        ) : (
          <ul className="ls-list" style={{ listStyle: "none", padding: 0, margin: 0 }}>
            {items.map((n) => (
              <li
                key={n.id}
                style={{
                  padding: "12px 0",
                  borderBottom: "1px solid var(--ls-border, #e5e7eb)",
                  opacity: n.read_at ? 0.72 : 1,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "flex-start" }}>
                  <div>
                    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                      {!n.read_at ? <span className="ls-badge ls-badge--info">{strings.notifications.unread}</span> : null}
                      <strong>{n.title ?? n.kind}</strong>
                    </div>
                    {n.body ? <p style={{ margin: "4px 0" }}>{n.body}</p> : null}
                    <small>{new Date(n.created_at).toLocaleString()}</small>{" "}
                    {n.link ? <Link to={n.link}>Open</Link> : null}
                  </div>
                  {!n.read_at ? (
                    <button type="button" className="ls-button ls-button--ghost" onClick={() => void markRead(n.id)} disabled={busy}>
                      {strings.notifications.markRead}
                    </button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
