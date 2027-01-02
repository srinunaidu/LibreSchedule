// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useRef, useState } from "react";

import { systemApi, type ReleaseNotes, type SystemStatus, type UpdateApplyJob } from "../api/system";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button, type BadgeTone } from "../components/ui";
import { strings } from "../i18n/strings";

function isActiveJob(status: string | undefined): boolean {
  return status === "queued" || status === "running";
}

type StatusCopy = typeof strings.systemStatusPage;

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asText(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value.trim() : null;
}

function jobStatusLabel(status: string | undefined, copy: StatusCopy): string {
  if (status === "queued") return copy.queued;
  if (status === "running") return copy.running;
  if (status === "succeeded") return copy.succeeded;
  if (status === "failed") return copy.failed;
  if (status === "cancelled") return copy.cancelled;
  return copy.updateIdle;
}

function jobBadge(status: string | undefined, updateAvailable: boolean, copy: StatusCopy): {
  tone: BadgeTone;
  label: string;
} {
  if (status === "queued") return { tone: "info", label: copy.updateQueued };
  if (status === "running") return { tone: "info", label: copy.updateRunning };
  if (status === "succeeded") return { tone: "success", label: copy.updateCompleted };
  if (status === "failed") return { tone: "danger", label: copy.updateFailed };
  if (status === "cancelled") return { tone: "warning", label: copy.cancelled };
  return updateAvailable
    ? { tone: "warning", label: copy.updateAvailable }
    : { tone: "success", label: copy.upToDate };
}

function ReleaseNotesView({
  notes,
  loading,
  copy,
}: {
  notes: ReleaseNotes | null;
  loading: boolean;
  copy: StatusCopy;
}) {
  if (loading && !notes?.body) {
    return <p className="ls-muted">{copy.releaseNotesLoading}</p>;
  }
  if (!notes?.body) {
    return (
      <p className="ls-muted">
        {copy.releaseNotesNone} {notes?.error ? `(${notes.error})` : ""}
        {notes?.html_url ? (
          <>
            {" "}
            <a href={notes.html_url} target="_blank" rel="noreferrer">
              {copy.viewReleases}
            </a>
          </>
        ) : null}
      </p>
    );
  }
  return (
    <div>
      <p className="ls-muted ls-mb-0">
        {notes.name || notes.tag || ""}
        {notes.published_at ? ` (${notes.published_at})` : ""}
      </p>
      <pre style={{ whiteSpace: "pre-wrap", maxHeight: 280, overflow: "auto" }}>{notes.body}</pre>
      {notes.html_url ? (
        <p className="ls-mb-0">
          <a href={notes.html_url} target="_blank" rel="noreferrer">
            {copy.viewReleases}
          </a>
        </p>
      ) : null}
    </div>
  );
}

export function SystemStatusPage() {
  const { user } = useAuth();
  const isAdmin = user?.role_code === "admin";
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  // OPS-1 portal update
  const [applyJob, setApplyJob] = useState<UpdateApplyJob | null>(null);
  const [showConfirm, setShowConfirm] = useState(false);
  const [releaseNotes, setReleaseNotes] = useState<ReleaseNotes | null>(null);
  const [releaseNotesLoading, setReleaseNotesLoading] = useState(false);
  const [applyBusy, setApplyBusy] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);
  const [applyNotice, setApplyNotice] = useState<string | null>(null);
  const refreshedJobRef = useRef<number | null>(null);

  const s = strings.systemStatusPage;

  const loadApplyLatest = useCallback(async () => {
    if (!isAdmin) return;
    const res = await systemApi.updateApplyLatest();
    if (res.ok) setApplyJob(res.data ?? null);
  }, [isAdmin]);

  const loadReleaseNotes = useCallback(async () => {
    if (!isAdmin) return;
    setReleaseNotesLoading(true);
    const res = await systemApi.releaseNotes();
    if (res.ok) setReleaseNotes(res.data);
    else {
      setReleaseNotes({
        repo: null,
        tag: null,
        name: null,
        body: null,
        html_url: null,
        published_at: null,
        status: "error",
        error: res.error.detail || "error",
      });
    }
    setReleaseNotesLoading(false);
  }, [isAdmin]);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    const res = await systemApi.status();
    if (res.ok) {
      setStatus(res.data);
    } else {
      setError(res.error.detail || s.loadError);
    }
    if (!silent) setLoading(false);
  }, [s.loadError]);

  useEffect(() => {
    void load();
    void loadApplyLatest();
    void loadReleaseNotes();
    const t = window.setInterval(() => {
      void load(true);
      void loadApplyLatest();
    }, 15000);
    return () => window.clearInterval(t);
  }, [load, loadApplyLatest, loadReleaseNotes]);

  // Poll faster while an update job is active.
  useEffect(() => {
    if (!isAdmin || !isActiveJob(applyJob?.status)) return;
    const t = window.setInterval(() => {
      void loadApplyLatest();
      void load(true);
    }, 3000);
    return () => window.clearInterval(t);
  }, [isAdmin, applyJob?.status, load, loadApplyLatest]);

  // Once an update finishes, refresh status/release metadata and confirmation details.
  useEffect(() => {
    if (!isAdmin || applyJob?.status !== "succeeded") return;
    if (refreshedJobRef.current === applyJob.id) return;
    refreshedJobRef.current = applyJob.id;
    void load(true);
    void loadReleaseNotes();
  }, [isAdmin, applyJob?.id, applyJob?.status, load, loadReleaseNotes]);

  async function onCheckUpdates() {
    setChecking(true);
    setNotice(null);
    const res = await systemApi.runUpdateCheck();
    if (res.ok) {
      setNotice(null);
      await load(true);
    } else {
      setNotice(res.error.detail || s.updateCheckError);
    }
    setChecking(false);
  }

  async function onOpenUpdateConfirm() {
    setApplyError(null);
    setApplyNotice(null);
    setShowConfirm(true);
    await loadReleaseNotes();
  }

  async function onConfirmUpdate() {
    setApplyBusy(true);
    setApplyError(null);
    setApplyNotice(null);
    const res = await systemApi.runUpdateApply();
    if (res.ok) {
      setApplyJob(res.data);
      setShowConfirm(false);
      setApplyNotice(s.updateRequested);
      void loadApplyLatest();
    } else {
      setApplyError(res.error.detail || s.updateFailed);
    }
    setApplyBusy(false);
  }

  if (loading && !status) {
    return (
      <div className="ls-page-stack">
        <PageHeader title={s.title} description={s.intro} />
        <LoadingState label={s.loading} />
      </div>
    );
  }

  const updateAvailable =
    status?.update_check?.status === "ok" &&
    !!status.update_check.latest &&
    !!status.update_check.current &&
    status.update_check.latest !== status.update_check.current;

  const applyResult = asRecord(applyJob?.result);
  const resultBefore = asRecord(applyResult.before);
  const resultAfter = asRecord(applyResult.after);
  const beforeRelease =
    asText(resultBefore.release) || status?.update_check?.current || status?.version || s.none;
  const beforeCommit =
    asText(resultBefore.git_sha) || asText(applyResult.current) || status?.git_sha || null;
  const afterRelease =
    asText(resultAfter.release) ||
    releaseNotes?.tag ||
    status?.update_check?.latest ||
    status?.version ||
    s.none;
  const afterCommit = asText(resultAfter.git_sha) || asText(applyResult.latest) || null;
  const badgeInfo = jobBadge(applyJob?.status, updateAvailable, s);
  const progressPct = Math.max(0, Math.min(100, applyJob?.progress_pct ?? 0));

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={s.title}
        description={s.intro}
        actions={
          <Button variant="secondary" onClick={() => void load()}>
            {s.refresh}
          </Button>
        }
      />

      {error ? <Alert kind="error">{error}</Alert> : null}
      {notice ? <Alert kind="error">{notice}</Alert> : null}

      {status ? (
        <>
          <div className="card-grid">
            <section className="ls-panel">
              <div className="ls-panel__header">
                <h3 className="ls-panel__title">{s.api}</h3>
                <Badge tone="info">{status.version}</Badge>
              </div>
              <dl className="ls-detail-grid">
                <div>
                  <dt>{s.version}</dt>
                  <dd>{status.version}</dd>
                </div>
                <div>
                  <dt>{s.gitSha}</dt>
                  <dd>{status.git_sha || s.none}</dd>
                </div>
              </dl>
            </section>

            <section className="ls-panel">
              <div className="ls-panel__header">
                <h3 className="ls-panel__title">{s.database}</h3>
                <Badge tone={status.db.reachable ? "success" : "danger"}>
                  {status.db.reachable ? s.yes : s.no}
                </Badge>
              </div>
              <dl className="ls-detail-grid">
                <div>
                  <dt>{s.reachable}</dt>
                  <dd>{status.db.reachable ? s.yes : s.no}</dd>
                </div>
                <div>
                  <dt>{s.migration}</dt>
                  <dd>
                    {status.db.migration_current || s.none} / {status.db.migration_head || s.none}
                  </dd>
                </div>
                <div>
                  <dt>{s.atHead}</dt>
                  <dd>
                    {status.db.at_head == null ? s.none : status.db.at_head ? s.yes : s.no}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="ls-panel">
              <div className="ls-panel__header">
                <h3 className="ls-panel__title">{s.worker}</h3>
                <Badge tone={status.worker.healthy ? "success" : "danger"}>
                  {status.worker.healthy ? s.healthy : s.unhealthy}
                </Badge>
              </div>
              <dl className="ls-detail-grid">
                <div>
                  <dt>{s.healthy}</dt>
                  <dd>{status.worker.healthy ? s.healthy : s.unhealthy}</dd>
                </div>
                <div>
                  <dt>{s.lastHeartbeat}</dt>
                  <dd>{status.worker.last_heartbeat_at || s.never}</dd>
                </div>
                <div>
                  <dt>{s.ageSeconds}</dt>
                  <dd>
                    {status.worker.age_seconds == null ? s.none : Math.round(status.worker.age_seconds)}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="ls-panel">
              <h3 className="ls-panel__title">{s.queue}</h3>
              <dl className="ls-detail-grid">
                <div>
                  <dt>{s.queued}</dt>
                  <dd>{status.queue.queued}</dd>
                </div>
                <div>
                  <dt>{s.running}</dt>
                  <dd>{status.queue.running}</dd>
                </div>
                <div>
                  <dt>{s.failed}</dt>
                  <dd>{status.queue.failed}</dd>
                </div>
                <div>
                  <dt>{s.cancelled}</dt>
                  <dd>{status.queue.cancelled}</dd>
                </div>
                <div>
                  <dt>{s.succeeded}</dt>
                  <dd>{status.queue.succeeded}</dd>
                </div>
              </dl>
            </section>

            <section className="ls-panel">
              <h3 className="ls-panel__title">{s.lastBackup}</h3>
              {status.last_backup ? (
                <dl className="ls-detail-grid">
                  <div>
                    <dt>{strings.backupsPage.id}</dt>
                    <dd>{status.last_backup.id || s.none}</dd>
                  </div>
                  <div>
                    <dt>{strings.backupsPage.createdAt}</dt>
                    <dd>{status.last_backup.created_at || s.none}</dd>
                  </div>
                  <div>
                    <dt>{strings.backupsPage.checksum}</dt>
                    <dd>{status.last_backup.checksum_status || s.none}</dd>
                  </div>
                </dl>
              ) : (
                <p className="ls-muted ls-mb-0">{s.none}</p>
              )}
            </section>

            <section className="ls-panel">
              <div className="ls-panel__header">
                <h3 className="ls-panel__title">{s.updateCheck}</h3>
                <Badge tone={status.update_check.status === "ok" ? "success" : "warning"}>
                  {status.update_check.status}
                </Badge>
              </div>
              <dl className="ls-detail-grid">
                <div>
                  <dt>{s.status}</dt>
                  <dd>{status.update_check.status}</dd>
                </div>
                <div>
                  <dt>{s.current}</dt>
                  <dd>{status.update_check.current || status.version}</dd>
                </div>
                <div>
                  <dt>{s.latest}</dt>
                  <dd>
                    {status.update_check.latest ||
                      (status.update_check.status === "ok" ? s.noReleasesYet : s.none)}
                  </dd>
                </div>
                <div>
                  <dt>{s.checkedAt}</dt>
                  <dd>{status.update_check.checked_at || s.never}</dd>
                </div>
                <div>
                  <dt>{s.lastError}</dt>
                  <dd>{status.update_check.last_error || s.none}</dd>
                </div>
              </dl>
              {status.update_check.compare_url ? (
                <p className="ls-mt-4 ls-mb-0">
                  <a href={status.update_check.compare_url} target="_blank" rel="noreferrer">
                    {status.update_check.latest ? s.compare : s.viewReleases}
                  </a>
                </p>
              ) : null}
              {isAdmin ? (
                <div className="ls-flex-row ls-mt-4">
                  <Button
                    variant="secondary"
                    disabled={checking}
                    onClick={() => void onCheckUpdates()}
                  >
                    {checking ? s.checking : s.triggerUpdateCheck}
                  </Button>
                  {!status.update_check.enabled ? (
                    <span className="ls-muted">{s.updateCheckDisabled}</span>
                  ) : null}
                </div>
              ) : null}
            </section>

            {isAdmin ? (
              <section className="ls-panel">
                <div className="ls-panel__header">
                  <h3 className="ls-panel__title">{s.portalUpdate}</h3>
                  <Badge tone={badgeInfo.tone}>{badgeInfo.label}</Badge>
                </div>
                {applyNotice ? <Alert kind="success">{applyNotice}</Alert> : null}
                {applyError ? <Alert kind="error">{applyError}</Alert> : null}
                <p className="ls-muted">{s.updateNowConfirmBody}</p>
                <div className="ls-flex-row ls-mt-4">
                  <Button
                    variant="primary"
                    disabled={applyBusy || isActiveJob(applyJob?.status)}
                    onClick={() => void onOpenUpdateConfirm()}
                  >
                    {isActiveJob(applyJob?.status) ? s.updateRunning : s.updateNow}
                  </Button>
                </div>

                <div className="ls-mt-4">
                  <h4 className="ls-panel__title">{s.updateStatus}</h4>
                  <dl className="ls-detail-grid">
                    <div><dt>{s.status}</dt><dd>{jobStatusLabel(applyJob?.status, s)}</dd></div>
                    <div><dt>{s.updateProgress}</dt><dd>{applyJob ? `${progressPct}%` : s.none}</dd></div>
                    <div><dt>{s.updateStarted}</dt><dd>{applyJob?.started_at || s.never}</dd></div>
                    <div><dt>{s.updateFinished}</dt><dd>{applyJob?.finished_at || s.never}</dd></div>
                  </dl>
                  {applyJob ? (
                    <>
                      <div
                        role="progressbar"
                        aria-label={s.updateProgress}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={progressPct}
                        style={{ height: 8, background: "var(--ls-border)", borderRadius: 999, overflow: "hidden" }}
                      >
                        <div style={{ width: `${progressPct}%`, height: "100%", background: "var(--ls-primary)" }} />
                      </div>
                      {applyJob.progress_message ? (
                        <p className="ls-muted ls-mt-4 ls-mb-0">{applyJob.progress_message}</p>
                      ) : null}
                    </>
                  ) : (
                    <p className="ls-muted ls-mb-0">{s.noUpdateJob}</p>
                  )}
                  {applyJob?.error ? <Alert kind="error">{applyJob.error}</Alert> : null}
                  {applyJob?.status === "failed" ? (
                    <Alert kind="warning">{s.rollbackGuidance}</Alert>
                  ) : null}
                  {applyJob?.status === "succeeded" ? (
                    <Alert kind="success">{s.updateSucceeded}</Alert>
                  ) : null}
                </div>

                {applyJob?.status === "succeeded" ? (
                  <div className="ls-mt-4">
                    <h4 className="ls-panel__title">{s.releaseConfirmation}</h4>
                    <dl className="ls-detail-grid">
                      <div><dt>{s.currentRelease}</dt><dd>{beforeRelease}</dd></div>
                      <div><dt>{s.currentCommit}</dt><dd>{beforeCommit || s.none}</dd></div>
                      <div><dt>{s.updatedRelease}</dt><dd>{afterRelease}</dd></div>
                      <div><dt>{s.updatedCommit}</dt><dd>{afterCommit || s.none}</dd></div>
                    </dl>
                    <h5 className="ls-panel__title ls-mt-4">{s.newInThisUpdate}</h5>
                    <ReleaseNotesView notes={releaseNotes} loading={releaseNotesLoading} copy={s} />
                  </div>
                ) : null}

                {showConfirm ? (
                  <div className="ls-panel ls-mt-4" role="dialog" aria-label={s.updateNowConfirmTitle}>
                    <h4 className="ls-panel__title">{s.updateNowConfirmTitle}</h4>
                    <p>{s.updateNowConfirmBody}</p>
                    <h5 className="ls-panel__title">{s.releaseNotes}</h5>
                    <ReleaseNotesView notes={releaseNotes} loading={releaseNotesLoading} copy={s} />
                    <div className="ls-flex-row ls-mt-4">
                      <Button variant="primary" disabled={applyBusy} onClick={() => void onConfirmUpdate()}>
                        {applyBusy ? s.updateRunning : s.confirmUpdate}
                      </Button>
                      <Button variant="secondary" disabled={applyBusy} onClick={() => setShowConfirm(false)}>
                        {s.cancel}
                      </Button>
                    </div>
                  </div>
                ) : null}
              </section>
            ) : null}
          </div>
          <p className="ls-muted ls-mb-0">{s.noSecrets}</p>
        </>
      ) : null}
    </div>
  );
}
