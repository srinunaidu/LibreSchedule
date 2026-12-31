// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";

import { backupsApi, type BackupRow } from "../api/backups";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

type JobState = { id: number; status: string; progress_pct: number; progress_message?: string | null; error?: string | null } | null;

async function fetchJob(id: number): Promise<JobState> {
  const res = await fetch(`/api/v1/jobs/${id}`, { credentials: "same-origin" });
  if (!res.ok) return null;
  return (await res.json()) as JobState;
}

export function BackupsPage() {
  const [items, setItems] = useState<BackupRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [job, setJob] = useState<JobState>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await backupsApi.list();
    if (res.ok) setItems(res.data.items || []);
    else setError(res.error.detail || strings.backupsPage.loadError);
    setLoading(false);
  }, []);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!job) return;
    if (["succeeded", "failed", "cancelled"].includes(job.status)) {
      if (job.status === "succeeded") void load();
      return;
    }
    const t = window.setInterval(async () => {
      const next = await fetchJob(job.id);
      if (next) setJob(next);
    }, 2000);
    return () => window.clearInterval(t);
  }, [job, load]);

  async function onRun() {
    setRunning(true);
    setNotice(null);
    const res = await backupsApi.create();
    if (res.ok) {
      setJob(res.data as unknown as JobState);
      setNotice(strings.backupsPage.running);
    } else {
      setNotice(res.error.detail || strings.backupsPage.runError);
    }
    setRunning(false);
  }

  return (
    <div className="page-stack">
      <PageHeader
        title={strings.backupsPage.title}
        description={strings.backupsPage.intro}
        actions={
          <button className="btn btn-primary" onClick={() => void onRun()} disabled={running}>
            {running ? strings.backupsPage.running : strings.backupsPage.run}
          </button>
        }
      />

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert" role="status">{notice}</div>}
      {job && (
        <div className="card">
          <strong>{strings.backupsPage.status}:</strong> {job.status} ({job.progress_pct}%)
          {job.progress_message ? <span className="muted"> — {job.progress_message}</span> : null}
          {job.error ? <div className="muted">{job.error}</div> : null}
        </div>
      )}

      <section className="card">
        <h3>{strings.backupsPage.restoreTitle}</h3>
        <p className="muted">{strings.backupsPage.restoreBody}</p>
        <pre><code>{strings.backupsPage.restoreCommand}</code></pre>
        <p className="muted">{strings.backupsPage.restoreForce}</p>
      </section>

      {loading ? <LoadingState label={strings.backupsPage.loading} /> : items.length === 0 ? <EmptyState message={strings.backupsPage.empty} /> : (
        <div className="card">
          <table className="table">
            <thead>
              <tr>
                <th>{strings.backupsPage.id}</th>
                <th>{strings.backupsPage.createdAt}</th>
                <th>{strings.backupsPage.appVersion}</th>
                <th>{strings.backupsPage.dbRevision}</th>
                <th>{strings.backupsPage.checksum}</th>
                <th>{strings.backupsPage.size}</th>
                <th>{strings.backupsPage.files}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((b) => (
                <tr key={b.id}>
                  <td>{b.id}</td>
                  <td>{b.created_at || "-"}</td>
                  <td>{b.app_version || "-"}</td>
                  <td>{b.db_revision || "-"}</td>
                  <td>{b.checksum_status}</td>
                  <td>{b.total_size_bytes}</td>
                  <td>
                    {b.files.filter((f) => ["db.dump", "uploads.tar.zst", "manifest.json"].includes(f.name)).map((f) => (
                      <span key={f.name} style={{ marginRight: 8 }}>
                        <a href={backupsApi.downloadUrl(b.id, f.name)}>{f.name}</a>
                      </span>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
