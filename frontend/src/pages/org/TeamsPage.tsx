// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { orgApi, type OrgRow } from "../../api/org";
import { Alert } from "../../components/Alert";
import { ImportLink } from "../../components/ImportLink";
import { PageHeader } from "../../components/PageHeader";
import { strings } from "../../i18n/strings";
import { unwrap } from "../../api/problems";

export function TeamsPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [form, setForm] = useState<OrgRow>({ site_id: "", code: "", name: "" });
  const [editing, setEditing] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const sites = useQuery({ queryKey: ["org","sites","all"], queryFn: () => orgApi.list("sites", { page:1, page_size:100, archived:false }).then(unwrap) });
  const list = useQuery({ queryKey: ["org", "teams", q, showArchived], queryFn: () => orgApi.list("teams", { q, archived: showArchived, page: 1, page_size: 50 }).then(unwrap) });

  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg(null); setErr(null);
    const body = { site_id: Number(form.site_id), code: form.code, name: form.name };
    const res = editing ? await orgApi.update("teams", editing, body) : await orgApi.create("teams", body);
    if (res.ok) { setMsg(strings.org.saved); setForm({ site_id: "", code: "", name: "" }); setEditing(null); await qc.invalidateQueries({ queryKey: ["org", "teams"] }); }
    else setErr(res.error.detail);
  }
  async function toggleArchive(row: OrgRow) {
    setMsg(null); setErr(null);
    const res = row.archived_at ? await orgApi.restore("teams", row.id) : await orgApi.archive("teams", row.id);
    if (res.ok) { setMsg(row.archived_at ? strings.org.restoredMsg : strings.org.archivedMsg); await qc.invalidateQueries({ queryKey: ["org","teams"] }); } else setErr(res.error.detail);
  }
  function startEdit(row: OrgRow) { setEditing(row.id); setForm({ site_id: String(row.site_id), code: row.code, name: row.name }); }

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.org.teamsTitle} actions={<ImportLink type="teams" />} />
      {msg ? <Alert kind="info">{msg}</Alert> : null}
      {err ? <Alert kind="error">{err}</Alert> : null}
      <form className="ls-form-grid" onSubmit={save} aria-label={strings.org.teamsTitle}>
        <label>{strings.org.site}
          <select value={form.site_id} onChange={(e) => setForm({ ...form, site_id: e.target.value })} required>
            <option value="">{strings.org.site}</option>
            {(sites.data?.items ?? []).map((s: OrgRow) => <option key={s.id} value={s.id}>{s.code}</option>)}
          </select>
        </label>
        <label>{strings.org.code}<input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required /></label>
        <label>{strings.org.name}<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
        <button type="submit">{editing ? strings.common.save : strings.org.create}</button>
        {editing ? <button type="button" onClick={() => { setEditing(null); setForm({ site_id: "", code: "", name: "" }); }}>{strings.common.cancel}</button> : null}
      </form>
      <div className="ls-toolbar">
        <label className="ls-field ls-field--grow">{strings.common.search}<input value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <label className="ls-check"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />{strings.org.archived}</label>
      </div>
      {list.isPending ? <p>{strings.common.loading}</p> : null}
      {list.isError ? <p>{strings.org.loadError}</p> : null}
      {list.data && list.data.items.length === 0 ? <p>{strings.org.empty}</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <div className="ls-table-wrap"><table className="ls-table"><thead><tr><th>{strings.org.site}</th><th>{strings.org.code}</th><th>{strings.org.name}</th><th>{strings.common.status}</th><th>{strings.common.actions}</th></tr></thead>
          <tbody>{list.data.items.map((row: OrgRow) => (
            <tr key={row.id}><td>{row.site_id}</td><td>{row.code}</td><td>{row.name}</td><td>{row.archived_at ? strings.org.archived : strings.org.active}</td>
              <td><button type="button" onClick={() => startEdit(row)}>{strings.org.edit}</button> <button type="button" onClick={() => void toggleArchive(row)}>{row.archived_at ? strings.org.restore : strings.org.archive}</button></td></tr>
          ))}</tbody></table></div>
      ) : null}
    </div>
  );
}
