// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useCallback, useEffect, useState } from "react";

import { IMPORT_TYPES, importsApi, type ImportBatch, type ImportRow } from "../api/imports";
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

function isTerminal(s: string) {
  return ["succeeded", "failed", "cancelled"].includes(s);
}

export function ImportsPage() {
  const [items, setItems] = useState<ImportBatch[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [batch, setBatch] = useState<ImportBatch | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [type, setType] = useState<string>("sites");
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [job, setJob] = useState<JobState>(null);
  const [rows, setRows] = useState<ImportRow[]>([]);
  const [confirmCommit, setConfirmCommit] = useState(false);
  const [allowPartial, setAllowPartial] = useState(false);
  const [deactivateMissing, setDeactivateMissing] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await importsApi.list();
    if (res.ok) setItems(res.data.items || []);
    else setError(res.error.detail || strings.importsPage.loadError);
    setLoading(false);
  }, []);

  useEffect(() => { void load(); }, [load]);

  const refreshBatch = useCallback(async (id: number) => {
    const res = await importsApi.get(id);
    if (res.ok) {
      setBatch(res.data);
      const m = (res.data.mapping as any)?.columns || {};
      if (m && typeof m === "object") setMapping(m);
      if (res.data.type) setType(res.data.type);
    }
  }, []);

  const loadRows = useCallback(async (id: number) => {
    const res = await importsApi.rows(id, "error");
    if (res.ok) setRows(res.data.items || []);
  }, []);

  useEffect(() => {
    if (!job) return;
    if (isTerminal(job.status)) {
      if (batch) { void refreshBatch(batch.id); void loadRows(batch.id); void load(); }
      return;
    }
    const t = window.setInterval(async () => {
      const next = await fetchJob(job.id);
      if (next) setJob(next);
    }, 1500);
    return () => window.clearInterval(t);
  }, [job, batch, refreshBatch, loadRows, load]);

  async function onUpload() {
    if (!file) return;
    setBusy(true); setError(null); setNotice(null);
    const res = await importsApi.upload(file);
    if (res.ok) {
      setBatch(res.data.batch);
      setNotice(res.data.warning || "Uploaded.");
      await load();
    } else {
      setError(res.error.detail || "Upload failed");
    }
    setBusy(false);
  }

  async function onSetType() {
    if (!batch) return;
    setBusy(true); setError(null);
    const res = await importsApi.setType(batch.id, { type, confirm_duplicate: true });
    if (res.ok) { setBatch(res.data); const m = (res.data.mapping as any)?.columns || {}; setMapping(m); setNotice("Type set."); }
    else setError(res.error.detail || "Failed to set type");
    setBusy(false);
  }

  async function onSaveMapping() {
    if (!batch) return;
    setBusy(true); setError(null);
    const res = await importsApi.setMapping(batch.id, mapping);
    if (res.ok) { setBatch(res.data); setNotice("Mapping saved."); }
    else setError(res.error.detail || "Failed to save mapping");
    setBusy(false);
  }

  async function watchJob(jobId: number | null | undefined) {
    if (!jobId) return;
    const j = await fetchJob(jobId);
    if (j) setJob(j);
  }

  async function onValidate() {
    if (!batch) return;
    setBusy(true); setError(null);
    const res = await importsApi.validate(batch.id);
    if (res.ok) { setBatch(res.data); setNotice("Validation enqueued."); await watchJob(res.data.validate_job_id); }
    else setError(res.error.detail || "Validate failed");
    setBusy(false);
  }

  async function onDryRun() {
    if (!batch) return;
    setBusy(true); setError(null);
    const res = await importsApi.dryRun(batch.id);
    if (res.ok) { setBatch(res.data); setNotice("Dry-run enqueued."); await watchJob(res.data.dry_run_job_id); }
    else setError(res.error.detail || "Dry-run failed");
    setBusy(false);
  }

  async function onCommit() {
    if (!batch) return;
    if (!confirmCommit) { setError("Please confirm commit."); return; }
    setBusy(true); setError(null);
    const idem = `ui-${batch.id}-${Date.now()}`;
    const res = await importsApi.commit(batch.id, { confirm: true, allow_partial: allowPartial, deactivate_missing: deactivateMissing, idempotency_key: idem });
    if (res.ok) { setBatch(res.data); setNotice("Commit enqueued."); await watchJob(res.data.commit_job_id); }
    else setError(res.error.detail || "Commit failed");
    setBusy(false);
  }

  async function onCancel() {
    if (!batch) return;
    setBusy(true); setError(null);
    const res = await importsApi.cancel(batch.id);
    if (res.ok) { setBatch(res.data); setNotice("Cancelled."); await load(); }
    else setError(res.error.detail || "Cancel failed");
    setBusy(false);
  }

  async function openBatch(id: number) {
    await refreshBatch(id);
    await loadRows(id);
    setJob(null);
    setNotice(null);
    setError(null);
  }

  const headers: string[] = ((batch?.mapping as any)?.headers as string[]) || [];
  const targetCols = headers.length > 0 ? Object.keys(mapping) : [];

  return (
    <div className="page-stack">
      <PageHeader
        title={strings.importsPage.title}
        description={strings.importsPage.intro}
        actions={
          <button className="btn" onClick={() => void load()} disabled={loading}>
            {strings.importsPage.refresh}
          </button>
        }
      />

      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {notice && <div className="alert" role="status">{notice}</div>}

      <section className="card">
        <h3>1. Upload</h3>
        <div className="row-gap">
          <input aria-label={strings.importsPage.importFile} type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] || null)} />
          <button className="btn btn-primary" onClick={() => void onUpload()} disabled={!file || busy}>{strings.importsPage.upload}</button>
        </div>
      </section>

      {batch && (
        <section className="card">
          <h3>Batch #{batch.id} — {batch.filename}</h3>
          <p className="muted">Status: <strong>{batch.status}</strong> {batch.type ? `| Type: ${batch.type}` : ""} | Rows: {batch.row_count} | Valid: {batch.valid_count} | Errors: {batch.error_count} | Warnings: {batch.warning_count}</p>
          {job && <p className="muted">Job: {job.status} ({job.progress_pct}%) {job.progress_message ? `— ${job.progress_message}` : ""} {job.error ? `— ${job.error}` : ""}</p>}

          <h4>2. Type</h4>
          <div className="row-gap">
            <select aria-label="Import type" value={type} onChange={(e) => setType(e.target.value)}>
              {IMPORT_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
            </select>
            <button className="btn" onClick={() => void onSetType()} disabled={busy}>{strings.importsPage.setType}</button>
          </div>
          <div className="row-gap" style={{ marginTop: 8, flexWrap: "wrap" }}>
            <span className="muted">Templates:</span>
            {["csv", "xlsx"].map((fmt) => (
              <a key={fmt} href={importsApi.templateUrl(type, fmt as "csv" | "xlsx")} style={{ marginRight: 8 }}>{type}.{fmt}</a>
            ))}
          </div>

          <h4>3. Mapping</h4>
          {headers.length === 0 ? <p className="muted">Set type to load headers.</p> : (
            <div>
              {targetCols.map((target) => (
                <div key={target} className="row-gap" style={{ marginBottom: 6 }}>
                  <label style={{ minWidth: 220 }}>{target}</label>
                  <select aria-label={`Map ${target}`} value={mapping[target] || ""} onChange={(e) => setMapping({ ...mapping, [target]: e.target.value })}>
                    <option value="">(unmapped)</option>
                    {headers.map((h) => <option key={h} value={h}>{h}</option>)}
                  </select>
                </div>
              ))}
              <button className="btn" onClick={() => void onSaveMapping()} disabled={busy}>{strings.importsPage.saveMapping}</button>
            </div>
          )}

          <h4>4-6. Validate / Dry-run / Commit</h4>
          {(type === "attendance") && <p className="muted" role="note">attendance import is not supported (post-MVP).</p>}
          {(type === "demand_history") && <p className="muted" role="note">demand_history import is deferred (B14).</p>}
          <div className="row-gap" style={{ flexWrap: "wrap" }}>
            <button className="btn" onClick={() => void onValidate()} disabled={busy}>{strings.importsPage.validate}</button>
            <button className="btn" onClick={() => void onDryRun()} disabled={busy}>{strings.importsPage.dryRun}</button>
            <label><input type="checkbox" checked={confirmCommit} onChange={(e) => setConfirmCommit(e.target.checked)} /> {strings.importsPage.confirmCommit}</label>
            <label><input type="checkbox" checked={allowPartial} onChange={(e) => setAllowPartial(e.target.checked)} /> {strings.importsPage.allowPartial}</label>
            <label><input type="checkbox" checked={deactivateMissing} onChange={(e) => setDeactivateMissing(e.target.checked)} /> {strings.importsPage.deactivateMissing}</label>
            <button className="btn btn-primary" onClick={() => void onCommit()} disabled={busy || !confirmCommit}>{strings.importsPage.commit}</button>
            <button className="btn" onClick={() => void onCancel()} disabled={busy}>{strings.importsPage.cancel}</button>
          </div>

          <h4>7. Summary / Errors</h4>
          <div className="row-gap" style={{ flexWrap: "wrap" }}>
            <a className="btn" href={importsApi.errorsCsvUrl(batch.id)}>{strings.importsPage.downloadErrors}</a>
            <a className="btn" href={importsApi.originalUrl(batch.id)}>{strings.importsPage.downloadOriginal}</a>
            {Boolean((batch.result as any)?.invites?.count) && !((batch.result as any)?.invites?.downloaded_at) && (
              <a className="btn" href={importsApi.invitesCsvUrl(batch.id)}>{strings.importsPage.downloadInvites}</a>
            )}
          </div>
          {Boolean((batch.result as any)?.invites?.count) && (
            <p className="muted">{strings.importsPage.invitesReady}: {(batch.result as any).invites.count}{(batch.result as any)?.invites?.downloaded_at ? ` (${strings.importsPage.invitesDownloaded})` : ""}</p>
          )}
          {batch.result && <pre style={{ whiteSpace: "pre-wrap" }}>{JSON.stringify(batch.result, null, 2)}</pre>}
          {rows.length > 0 && (
            <table className="table">
              <thead><tr><th>{strings.importsPage.row}</th><th>{strings.importsPage.status}</th><th>{strings.importsPage.errors}</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}><td>{r.row_number}</td><td>{r.status}</td><td><code>{JSON.stringify(r.errors || [])}</code></td></tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      <section className="card">
        <h3>{strings.importsPage.importCenter}</h3>
        {loading ? <LoadingState label={strings.importsPage.loading} rows={3} /> : items.length === 0 ? <EmptyState message={strings.importsPage.empty} /> : (
          <table className="table">
            <thead><tr><th>{strings.importsPage.id}</th><th>{strings.importsPage.type}</th><th>{strings.importsPage.status}</th><th>{strings.importsPage.file}</th><th>{strings.importsPage.rows}</th><th>{strings.importsPage.errors}</th><th>{strings.importsPage.created}</th><th></th></tr></thead>
            <tbody>
              {items.map((b) => (
                <tr key={b.id}>
                  <td>{b.id}</td>
                  <td>{b.type || "-"}</td>
                  <td>{b.status}</td>
                  <td>{b.filename}</td>
                  <td>{b.row_count}</td>
                  <td>{b.error_count}</td>
                  <td>{b.created_at || "-"}</td>
                  <td><button className="btn" onClick={() => void openBatch(b.id)}>{strings.importsPage.resume}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
