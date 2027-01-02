// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { Link } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { orgApi, type OrgRow } from "../../api/org";
import { workforceApi, type Row } from "../../api/workforce";
import { unwrap } from "../../api/problems";
import { Alert } from "../../components/Alert";
import { ImportLink } from "../../components/ImportLink";
import { PageHeader } from "../../components/PageHeader";
import { strings } from "../../i18n/strings";

const EMPTY = {
  employee_number: "",
  first_name: "",
  last_name: "",
  email: "",
  site_id: "",
  team_id: "",
  job_role_id: "",
  employment_status: "active",
  contracted_hours_per_week: "40",
  max_hours_per_week: "40",
  seniority_date: "",
};

export function AssociatesPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [form, setForm] = useState<Record<string, string>>(EMPTY);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const list = useQuery({
    queryKey: ["workforce", "employees", q, showArchived],
    queryFn: () => workforceApi.listEmployees({ q, archived: showArchived, page: 1, page_size: 50 }).then(unwrap),
  });
  const sites = useQuery({ queryKey: ["org", "sites", "all"], queryFn: () => orgApi.list("sites", { page: 1, page_size: 100 }).then(unwrap) });
  const teams = useQuery({ queryKey: ["org", "teams", "all", form.site_id], queryFn: () => orgApi.list("teams", { page: 1, page_size: 100, site_id: form.site_id || undefined }).then(unwrap) });
  const roles = useQuery({ queryKey: ["org", "job-roles", "all"], queryFn: () => orgApi.list("job-roles", { page: 1, page_size: 100 }).then(unwrap) });

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null); setErr(null);
    const body = {
      ...form,
      site_id: Number(form.site_id),
      team_id: form.team_id ? Number(form.team_id) : null,
      job_role_id: Number(form.job_role_id),
      email: form.email || null,
      seniority_date: form.seniority_date || null,
    };
    const res = await workforceApi.createEmployee(body);
    if (res.ok) {
      setMsg(strings.workforce.saved);
      setForm(EMPTY);
      await qc.invalidateQueries({ queryKey: ["workforce", "employees"] });
    } else setErr(res.error.detail);
  }

  async function toggleArchive(row: Row) {
    setMsg(null); setErr(null);
    const res = row.archived_at ? await workforceApi.restoreEmployee(row.id) : await workforceApi.archiveEmployee(row.id);
    if (res.ok) {
      setMsg(row.archived_at ? strings.workforce.restoredMsg : strings.workforce.archivedMsg);
      await qc.invalidateQueries({ queryKey: ["workforce", "employees"] });
    } else setErr(res.error.detail);
  }

  const siteItems = (sites.data?.items ?? []) as OrgRow[];
  const teamItems = (teams.data?.items ?? []) as OrgRow[];
  const roleItems = (roles.data?.items ?? []) as OrgRow[];

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.workforce.title} actions={<ImportLink type="employees" />} />
      {msg ? <Alert kind="info">{msg}</Alert> : null}
      {err ? <Alert kind="error">{err}</Alert> : null}

      <form className="ls-form-grid" onSubmit={create} aria-label={strings.workforce.create}>
        <h3>{strings.workforce.create}</h3>
        <label>{strings.workforce.employeeNumber}<input value={form.employee_number} onChange={(e) => setForm({ ...form, employee_number: e.target.value })} required /></label>
        <label>{strings.workforce.firstName}<input value={form.first_name} onChange={(e) => setForm({ ...form, first_name: e.target.value })} required /></label>
        <label>{strings.workforce.lastName}<input value={form.last_name} onChange={(e) => setForm({ ...form, last_name: e.target.value })} required /></label>
        <label>{strings.workforce.email}<input type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
        <label>{strings.workforce.site}
          <select value={form.site_id} onChange={(e) => setForm({ ...form, site_id: e.target.value, team_id: "" })} required>
            <option value="">—</option>
            {siteItems.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label>{strings.workforce.team}
          <select value={form.team_id} onChange={(e) => setForm({ ...form, team_id: e.target.value })}>
            <option value="">—</option>
            {teamItems.filter((t) => !form.site_id || String(t.site_id) === String(form.site_id)).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
        </label>
        <label>{strings.workforce.jobRole}
          <select value={form.job_role_id} onChange={(e) => setForm({ ...form, job_role_id: e.target.value })} required>
            <option value="">—</option>
            {roleItems.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
          </select>
        </label>
        <label>{strings.workforce.status}
          <select value={form.employment_status} onChange={(e) => setForm({ ...form, employment_status: e.target.value })}>
            <option value="active">{strings.workforce.statusActive}</option>
            <option value="leave">{strings.workforce.statusLeave}</option>
            <option value="inactive">{strings.workforce.statusInactive}</option>
            <option value="terminated">{strings.workforce.statusTerminated}</option>
          </select>
        </label>
        <label>{strings.workforce.contractedHours}<input type="number" step="0.25" value={form.contracted_hours_per_week} onChange={(e) => setForm({ ...form, contracted_hours_per_week: e.target.value })} required /></label>
        <label>{strings.workforce.maxHours}<input type="number" step="0.25" value={form.max_hours_per_week} onChange={(e) => setForm({ ...form, max_hours_per_week: e.target.value })} required /></label>
        <label>{strings.workforce.seniorityDate}<input type="date" value={form.seniority_date} onChange={(e) => setForm({ ...form, seniority_date: e.target.value })} /></label>
        <button type="submit">{strings.workforce.create}</button>
      </form>

      <div className="ls-toolbar">
        <label className="ls-field ls-field--grow">{strings.common.search}<input value={q} onChange={(e) => setQ(e.target.value)} placeholder={strings.workforce.searchPlaceholder} /></label>
        <label className="ls-check"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />{strings.workforce.archived}</label>
      </div>

      {list.isPending ? <p>{strings.common.loading}</p> : null}
      {list.isError ? <p>{strings.workforce.loadError}</p> : null}
      {list.data && list.data.items.length === 0 ? <p>{strings.workforce.empty}</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <div className="ls-table-wrap"><table className="ls-table">
          <thead>
            <tr>
              <th>{strings.workforce.employeeNumber}</th>
              <th>{strings.workforce.lastName}</th>
              <th>{strings.workforce.firstName}</th>
              <th>{strings.workforce.email}</th>
              <th>{strings.workforce.status}</th>
              <th>{strings.workforce.recordStatus}</th>
              <th>{strings.common.actions}</th>
            </tr>
          </thead>
          <tbody>
            {list.data.items.map((row: Row) => (
              <tr key={row.id}>
                <td><Link to={`/associates/${row.id}`}>{row.employee_number}</Link></td>
                <td>{row.last_name}</td>
                <td>{row.first_name}</td>
                <td>{row.email ?? ""}</td>
                <td>{row.employment_status}</td>
                <td>{row.archived_at ? strings.workforce.archived : strings.workforce.active}</td>
                <td>
                  <Link to={`/associates/${row.id}`}>{strings.org.edit}</Link>{" "}
                  <button type="button" onClick={() => void toggleArchive(row)}>{row.archived_at ? strings.workforce.restore : strings.workforce.archive}</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      ) : null}
    </div>
  );
}
