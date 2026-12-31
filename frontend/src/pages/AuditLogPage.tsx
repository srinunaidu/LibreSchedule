// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useAuth } from "../auth/AuthProvider";
import { auditApi, type AuditRow } from "../api/audit";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

type Filters = {
  action: string;
  actor_user_id: string;
  resource_type: string;
  resource_id: string;
  from: string;
  to: string;
};

const empty: Filters = { action: "", actor_user_id: "", resource_type: "", resource_id: "", from: "", to: "" };

export function AuditLogPage() {
  const { user } = useAuth();
  const isAdmin = user?.role_code === "admin";
  const [items, setItems] = useState<AuditRow[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize] = useState(25);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filters, setFilters] = useState<Filters>(empty);
  const [applied, setApplied] = useState<Filters>(empty);
  const [expanded, setExpanded] = useState<number | null>(null);
  const [exporting, setExporting] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const res = await auditApi.list({ page, page_size: pageSize, ...applied });
    if (res.ok) {
      setItems(res.data.items || []);
      setTotal(res.data.total || 0);
    } else {
      setError(res.error.detail || strings.auditLogPage.loadError);
    }
    setLoading(false);
  }, [page, pageSize, applied]);

  useEffect(() => { void load(); }, [load]);

  function onApply(e: FormEvent) {
    e.preventDefault();
    setPage(1);
    setApplied({ ...filters });
  }

  function onClear() {
    setFilters(empty);
    setApplied(empty);
    setPage(1);
  }

  async function onExport() {
    setExporting(true);
    const res = await auditApi.exportCsv(applied);
    if (res.ok) {
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url;
      a.download = "audit.csv";
      a.click();
      URL.revokeObjectURL(url);
    } else {
      const err = (res as { ok: false; error?: { detail?: string } }).error;
      setError(err?.detail || strings.auditLogPage.exportError);
    }
    setExporting(false);
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="page-stack">
      <PageHeader
        title={strings.auditLogPage.title}
        description={strings.auditLogPage.intro}
        actions={isAdmin ? (
          <button className="btn" onClick={() => void onExport()} disabled={exporting}>
            {strings.auditLogPage.export}
          </button>
        ) : undefined}
      />

      {error && <div className="alert alert-error" role="alert">{error}</div>}

      <form className="card filters" onSubmit={onApply}>
        <div className="grid-3">
          <label>{strings.auditLogPage.action}<input value={filters.action} onChange={(e) => setFilters({ ...filters, action: e.target.value })} /></label>
          <label>{strings.auditLogPage.actorUserId}<input value={filters.actor_user_id} onChange={(e) => setFilters({ ...filters, actor_user_id: e.target.value })} /></label>
          <label>{strings.auditLogPage.resourceType}<input value={filters.resource_type} onChange={(e) => setFilters({ ...filters, resource_type: e.target.value })} /></label>
          <label>{strings.auditLogPage.resourceId}<input value={filters.resource_id} onChange={(e) => setFilters({ ...filters, resource_id: e.target.value })} /></label>
          <label>{strings.auditLogPage.from}<input type="datetime-local" value={filters.from} onChange={(e) => setFilters({ ...filters, from: e.target.value })} /></label>
          <label>{strings.auditLogPage.to}<input type="datetime-local" value={filters.to} onChange={(e) => setFilters({ ...filters, to: e.target.value })} /></label>
        </div>
        <div className="row-gap">
          <button className="btn btn-primary" type="submit">{strings.auditLogPage.apply}</button>
          <button className="btn" type="button" onClick={onClear}>{strings.auditLogPage.clear}</button>
        </div>
      </form>

      {loading ? <LoadingState label={strings.auditLogPage.loading} /> : items.length === 0 ? <EmptyState message={strings.auditLogPage.empty} /> : (
        <div className="card">
          <table className="table">
            <thead>
              <tr>
                <th>{strings.auditLogPage.at}</th>
                <th>{strings.auditLogPage.actor}</th>
                <th>{strings.auditLogPage.role}</th>
                <th>{strings.auditLogPage.actionCol}</th>
                <th>{strings.auditLogPage.resource}</th>
                <th>{strings.auditLogPage.details}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <FragmentRow key={row.id} row={row} expanded={expanded === row.id} onToggle={() => setExpanded(expanded === row.id ? null : row.id)} />
              ))}
            </tbody>
          </table>
          <div className="row-gap" style={{ marginTop: 12 }}>
            <button className="btn" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>{strings.auditLogPage.previous}</button>
            <span className="muted">{strings.auditLogPage.page} {page} / {totalPages} ({total})</span>
            <button className="btn" disabled={page >= totalPages} onClick={() => setPage((p) => p + 1)}>{strings.auditLogPage.next}</button>
          </div>
        </div>
      )}
    </div>
  );
}

function FragmentRow({ row, expanded, onToggle }: { row: AuditRow; expanded: boolean; onToggle: () => void }) {
  const hasDetails = row.before != null || row.after != null;
  return (
    <>
      <tr>
        <td>{row.at}</td>
        <td>{row.actor_user_id ?? "-"}</td>
        <td>{row.actor_role ?? "-"}</td>
        <td>{row.action}</td>
        <td>{row.resource_type}{row.resource_id != null ? ` #${row.resource_id}` : ""}</td>
        <td>
          {hasDetails ? <button className="btn btn-link" type="button" onClick={onToggle}>{strings.auditLogPage.details}</button> : <span className="muted">{strings.auditLogPage.noDetails}</span>}
        </td>
      </tr>
      {expanded && hasDetails && (
        <tr>
          <td colSpan={6}>
            <div className="grid-2">
              <div>
                <strong>{strings.auditLogPage.before}</strong>
                <pre><code>{JSON.stringify(row.before, null, 2)}</code></pre>
              </div>
              <div>
                <strong>{strings.auditLogPage.after}</strong>
                <pre><code>{JSON.stringify(row.after, null, 2)}</code></pre>
              </div>
            </div>
          </td>
        </tr>
      )}
    </>
  );
}
