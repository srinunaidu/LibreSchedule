// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";

import {
  backupsApi,
  type BackupRestorePreview,
  type BackupRow,
} from "../api/backups";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui";
import { strings, t } from "../i18n/strings";

type JobState = { id: number; status: string; progress_pct: number; progress_message?: string | null; error?: string | null } | null;

async function fetchJob(id: number): Promise<JobState> {
  const res = await fetch(`/api/v1/jobs/${id}`, { credentials: "same-origin" });
  if (!res.ok) return null;
  return (await res.json()) as JobState;
}

export function BackupsPage() {
  const s = strings.backupsPage;
  const [items, setItems] = useState<BackupRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [job, setJob] = useState<JobState>(null);

  const [previewFor, setPreviewFor] = useState<string | null>(null);
  const [preview, setPreview] = useState<BackupRestorePreview | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [confirmPhrase, setConfirmPhrase] = useState("");
  const [acknowledge, setAcknowledge] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await backupsApi.list();
    if (res.ok) setItems(res.data.items || []);
    else setError(res.error.detail || s.loadError);
    setLoading(false);
  }, [s.loadError]);

  useEffect(() => { void load(); }, [load]);

  useEffect(() => {
    if (!job) return;
    if (["succeeded", "failed", "cancelled"].includes(job.status)) {
      if (job.status === "succeeded") void load();
      return;
    }
    const timer = window.setInterval(async () => {
      const next = await fetchJob(job.id);
      if (next) setJob(next);
    }, 2000);
    return () => window.clearInterval(timer);
  }, [job, load]);

  async function onRun() {
    setRunning(true);
    setNotice(null);
    const res = await backupsApi.create();
    if (res.ok) {
      setJob(res.data as unknown as JobState);
      setNotice(s.running);
    } else {
      setNotice(res.error.detail || s.runError);
    }
    setRunning(false);
  }

  async function openRestorePreview(backupId: string) {
    setPreviewFor(backupId);
    setPreview(null);
    setPreviewError(null);
    setPreviewLoading(true);
    setConfirmPhrase("");
    setAcknowledge(false);
    setRestoreError(null);
    const verified = await backupsApi.verify(backupId);
    if (!verified.ok) {
      setPreviewError(verified.error.detail || s.previewError);
      setPreviewLoading(false);
      return;
    }
    const res = await backupsApi.restorePreview(backupId);
    if (res.ok) setPreview(res.data);
    else setPreviewError(res.error.detail || s.previewError);
    setPreviewLoading(false);
  }

  function closePreview() {
    setPreviewFor(null);
    setPreview(null);
    setPreviewError(null);
    setConfirmPhrase("");
    setAcknowledge(false);
    setRestoreError(null);
  }

  async function startRestore() {
    if (!preview) return;
    setRestoring(true);
    setRestoreError(null);
    const res = await backupsApi.restore(preview.backup_id, {
      confirm_backup_id: preview.backup_id,
      confirm_phrase: confirmPhrase.trim(),
      acknowledge_data_loss: acknowledge,
    });
    if (res.ok) {
      setNotice(s.restoreStarted);
      closePreview();
    } else {
      setRestoreError(res.error.detail || s.restoreError);
    }
    setRestoring(false);
  }

  const canRestore =
    !!preview &&
    preview.can_restore &&
    confirmPhrase.trim() === preview.requires.confirmation_phrase &&
    acknowledge &&
    !restoring;

  const countTables = preview
    ? Array.from(
        new Set([
          ...Object.keys(preview.impact.backup_row_counts),
          ...Object.keys(preview.impact.current_row_counts),
        ]),
      ).sort()
    : [];

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={s.title}
        description={s.intro}
        actions={
          <Button onClick={() => void onRun()} disabled={running}>
            {running ? s.running : s.run}
          </Button>
        }
      />

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}
      {notice ? <div className="ls-alert ls-alert--success" role="status">{notice}</div> : null}
      {job ? (
        <div className="ls-panel ls-flex-row">
          <span>
            <strong>{s.status}:</strong> {job.status} ({job.progress_pct}%)
          </span>
          <span className="ls-badge ls-badge--info">{job.status}</span>
          {job.progress_message ? <span className="ls-muted">— {job.progress_message}</span> : null}
          {job.error ? <span className="ls-muted">{job.error}</span> : null}
        </div>
      ) : null}

      <section className="ls-panel">
        <h3 className="ls-panel__title">{s.restoreTitle}</h3>
        <p className="ls-muted">{s.restoreBody}</p>
        <p className="ls-muted">{s.restoreForce}</p>
      </section>

      {previewFor ? (
        <section className="ls-panel" aria-label={t(s.previewTitle, { id: previewFor })}>
          <div className="ls-flex-row">
            <h3 className="ls-panel__title">{t(s.previewTitle, { id: previewFor })}</h3>
            <button className="ls-button ls-button--ghost ls-button--sm" type="button" onClick={closePreview}>
              {s.cancel}
            </button>
          </div>
          {previewLoading ? <LoadingState label={s.verifying} /> : null}
          {previewError ? <div className="ls-alert ls-alert--error" role="alert">{previewError}</div> : null}
          {preview ? (
            <div className="ls-page-stack">
              <div className="ls-alert ls-alert--info" role="status">
                <div>
                  <strong>
                    {preview.verification.verified ? s.verificationOk : s.verificationFailed}
                  </strong>{" "}
                  — {preview.verification.checksum_status}
                </div>
                <div>
                  <strong>
                    {preview.current.maintenance_mode ? s.maintenanceOn : s.maintenanceOff}
                  </strong>
                </div>
                <div>
                  <strong>
                    {preview.compatibility.revision_matches ? s.revisionMatches : s.revisionMismatch}
                  </strong>{" "}
                  — {t(s.revision, {
                    backup: preview.compatibility.backup_db_revision ?? "-",
                    current: preview.compatibility.current_db_revision ?? "-",
                  })}
                </div>
              </div>

              <div>
                <h4>{s.warnings}</h4>
                <ul>
                  {preview.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              </div>

              <div className="ls-table-wrap">
                <table className="ls-table">
                  <thead>
                    <tr>
                      <th>{s.tableColumn}</th>
                      <th>{s.backupCounts}</th>
                      <th>{s.currentCounts}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {countTables.map((table) => (
                      <tr key={table}>
                        <td>{table}</td>
                        <td>{String(preview.impact.backup_row_counts[table] ?? "-")}</td>
                        <td>{String(preview.impact.current_row_counts[table] ?? "-")}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="ls-field">
                <label className="ls-label" htmlFor="restore-confirm-phrase">
                  {t(s.confirmLabel, { phrase: preview.requires.confirmation_phrase })}
                </label>
                <input
                  className="ls-input"
                  id="restore-confirm-phrase"
                  type="text"
                  autoComplete="off"
                  value={confirmPhrase}
                  onChange={(event) => setConfirmPhrase(event.target.value)}
                />
              </div>
              <label className="ls-check">
                <input
                  type="checkbox"
                  checked={acknowledge}
                  onChange={(event) => setAcknowledge(event.target.checked)}
                />
                {s.acknowledgeLabel}
              </label>
              {restoreError ? <div className="ls-alert ls-alert--error" role="alert">{restoreError}</div> : null}
              {!preview.can_restore ? <p className="ls-muted">{s.cannotRestore}</p> : null}
              <div>
                <button
                  className="ls-button ls-button--danger"
                  type="button"
                  disabled={!canRestore}
                  onClick={() => void startRestore()}
                >
                  {restoring ? s.restoring : s.restoreButton}
                </button>
              </div>
            </div>
          ) : null}
        </section>
      ) : null}

      {loading ? <LoadingState label={s.loading} /> : items.length === 0 ? <EmptyState message={s.empty} /> : (
        <div className="ls-table-wrap">
          <table className="ls-table">
            <thead>
              <tr>
                <th>{s.id}</th>
                <th>{s.createdAt}</th>
                <th>{s.appVersion}</th>
                <th>{s.dbRevision}</th>
                <th>{s.checksum}</th>
                <th>{s.size}</th>
                <th>{s.files}</th>
                <th>{s.actions}</th>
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
                      <span key={f.name} className="ls-file-link">
                        <a href={backupsApi.downloadUrl(b.id, f.name)}>{f.name}</a>
                      </span>
                    ))}
                  </td>
                  <td>
                    <button
                      className="ls-button ls-button--secondary ls-button--sm"
                      type="button"
                      onClick={() => void openRestorePreview(b.id)}
                    >
                      {s.verifyAndPreview}
                    </button>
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
