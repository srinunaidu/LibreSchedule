// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";

import { useAuth } from "../auth/AuthProvider";
import { systemApi, type SystemStatus } from "../api/system";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

export function SystemStatusPage() {
  const { user } = useAuth();
  const isAdmin = user?.role_code === "admin";
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    const res = await systemApi.status();
    if (res.ok) {
      setStatus(res.data);
    } else {
      setError(res.error.detail || strings.systemStatusPage.loadError);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    void load();
    const t = window.setInterval(() => void load(true), 15000);
    return () => window.clearInterval(t);
  }, [load]);

  async function onCheckUpdates() {
    setChecking(true);
    setNotice(null);
    const res = await systemApi.runUpdateCheck();
    if (res.ok) {
      setNotice(null);
      await load(true);
    } else {
      setNotice(res.error.detail || strings.systemStatusPage.updateCheckError);
    }
    setChecking(false);
  }

  if (loading && !status) {
    return (
      <div className="page-stack">
        <PageHeader title={strings.systemStatusPage.title} description={strings.systemStatusPage.intro} />
        <LoadingState label={strings.systemStatusPage.loading} />
      </div>
    );
  }

  return (
    <div className="page-stack">
      <PageHeader
        title={strings.systemStatusPage.title}
        description={strings.systemStatusPage.intro}
        actions={
          <button className="btn" onClick={() => void load()}>
            {strings.systemStatusPage.refresh}
          </button>
        }
      />

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert alert-error" role="alert">{notice}</div>}

      {status && (
        <>
          <div className="card-grid">
            <section className="card">
              <h3>{strings.systemStatusPage.api}</h3>
              <dl className="kv">
                <dt>{strings.systemStatusPage.version}</dt><dd>{status.version}</dd>
                <dt>{strings.systemStatusPage.gitSha}</dt><dd>{status.git_sha || strings.systemStatusPage.none}</dd>
              </dl>
            </section>

            <section className="card">
              <h3>{strings.systemStatusPage.database}</h3>
              <dl className="kv">
                <dt>{strings.systemStatusPage.reachable}</dt><dd>{status.db.reachable ? strings.systemStatusPage.yes : strings.systemStatusPage.no}</dd>
                <dt>{strings.systemStatusPage.migration}</dt><dd>{status.db.migration_current || strings.systemStatusPage.none} / {status.db.migration_head || strings.systemStatusPage.none}</dd>
                <dt>{strings.systemStatusPage.atHead}</dt><dd>{status.db.at_head == null ? strings.systemStatusPage.none : status.db.at_head ? strings.systemStatusPage.yes : strings.systemStatusPage.no}</dd>
              </dl>
            </section>

            <section className="card">
              <h3>{strings.systemStatusPage.worker}</h3>
              <dl className="kv">
                <dt>{strings.systemStatusPage.healthy}</dt><dd>{status.worker.healthy ? strings.systemStatusPage.healthy : strings.systemStatusPage.unhealthy}</dd>
                <dt>{strings.systemStatusPage.lastHeartbeat}</dt><dd>{status.worker.last_heartbeat_at || strings.systemStatusPage.never}</dd>
                <dt>{strings.systemStatusPage.ageSeconds}</dt><dd>{status.worker.age_seconds == null ? strings.systemStatusPage.none : Math.round(status.worker.age_seconds)}</dd>
              </dl>
            </section>

            <section className="card">
              <h3>{strings.systemStatusPage.queue}</h3>
              <dl className="kv">
                <dt>{strings.systemStatusPage.queued}</dt><dd>{status.queue.queued}</dd>
                <dt>{strings.systemStatusPage.running}</dt><dd>{status.queue.running}</dd>
                <dt>{strings.systemStatusPage.failed}</dt><dd>{status.queue.failed}</dd>
                <dt>{strings.systemStatusPage.cancelled}</dt><dd>{status.queue.cancelled}</dd>
                <dt>{strings.systemStatusPage.succeeded}</dt><dd>{status.queue.succeeded}</dd>
              </dl>
            </section>

            <section className="card">
              <h3>{strings.systemStatusPage.lastBackup}</h3>
              {status.last_backup ? (
                <dl className="kv">
                  <dt>{strings.backupsPage.id}</dt><dd>{status.last_backup.id || strings.systemStatusPage.none}</dd>
                  <dt>{strings.backupsPage.createdAt}</dt><dd>{status.last_backup.created_at || strings.systemStatusPage.none}</dd>
                  <dt>{strings.backupsPage.checksum}</dt><dd>{status.last_backup.checksum_status || strings.systemStatusPage.none}</dd>
                </dl>
              ) : <p className="muted">{strings.systemStatusPage.none}</p>}
            </section>

            <section className="card">
              <h3>{strings.systemStatusPage.updateCheck}</h3>
              <dl className="kv">
                <dt>{strings.systemStatusPage.status}</dt><dd>{status.update_check.status}</dd>
                <dt>{strings.systemStatusPage.current}</dt><dd>{status.update_check.current || status.version}</dd>
                <dt>{strings.systemStatusPage.latest}</dt><dd>{status.update_check.latest || strings.systemStatusPage.none}</dd>
                <dt>{strings.systemStatusPage.checkedAt}</dt><dd>{status.update_check.checked_at || strings.systemStatusPage.never}</dd>
                <dt>{strings.systemStatusPage.lastError}</dt><dd>{status.update_check.last_error || strings.systemStatusPage.none}</dd>
              </dl>
              {status.update_check.compare_url && (
                <p><a href={status.update_check.compare_url} target="_blank" rel="noreferrer">{strings.systemStatusPage.compare}</a></p>
              )}
              {isAdmin && (
                <div className="row-gap">
                  <button className="btn" disabled={checking} onClick={() => void onCheckUpdates()}>
                    {checking ? strings.systemStatusPage.checking : strings.systemStatusPage.triggerUpdateCheck}
                  </button>
                  {!status.update_check.enabled && <span className="muted">{strings.systemStatusPage.updateCheckDisabled}</span>}
                </div>
              )}
            </section>
          </div>
          <p className="muted">{strings.systemStatusPage.noSecrets}</p>
        </>
      )}
    </div>
  );
}
