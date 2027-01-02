// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { orgApi, type OrgRow } from "../../api/org";
import { Alert } from "../../components/Alert";
import { ImportLink } from "../../components/ImportLink";
import { PageHeader } from "../../components/PageHeader";
import { strings } from "../../i18n/strings";
import { unwrap } from "../../api/problems";

export function SitesPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [showArchived, setShowArchived] = useState(false);
  const [form, setForm] = useState<OrgRow>({ code: "", name: "", timezone: "UTC", address: "" });
  const [editing, setEditing] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const list = useQuery({
    queryKey: ["org", "sites", q, showArchived],
    queryFn: () => orgApi.list("sites", { q, archived: showArchived, page: 1, page_size: 50 }).then(unwrap),
  });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null); setErr(null);
    const body = { code: form.code, name: form.name, timezone: form.timezone, address: form.address || null };
    const res = editing ? await orgApi.update("sites", editing, body) : await orgApi.create("sites", body);
    if (res.ok) {
      setMsg(strings.org.saved);
      setForm({ code: "", name: "", timezone: "UTC", address: "" });
      setEditing(null);
      await qc.invalidateQueries({ queryKey: ["org", "sites"] });
    } else {
      setErr(res.error.detail);
    }
  }

  async function toggleArchive(row: OrgRow) {
    setMsg(null); setErr(null);
    const res = row.archived_at ? await orgApi.restore("sites", row.id) : await orgApi.archive("sites", row.id);
    if (res.ok) {
      setMsg(row.archived_at ? strings.org.restoredMsg : strings.org.archivedMsg);
      await qc.invalidateQueries({ queryKey: ["org", "sites"] });
    } else setErr(res.error.detail);
  }

  function startEdit(row: OrgRow) {
    setEditing(row.id);
    setForm({ code: row.code, name: row.name, timezone: row.timezone, address: row.address ?? "" });
  }

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.org.sitesTitle} actions={<ImportLink type="sites" />} />
      {msg ? <Alert kind="info">{msg}</Alert> : null}
      {err ? <Alert kind="error">{err}</Alert> : null}
      <form className="ls-form-grid" onSubmit={save} aria-label={strings.org.sitesTitle}>
        <label>{strings.org.code}<input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required /></label>
        <label>{strings.org.name}<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
        <label>{strings.org.timezone}<input value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} required /></label>
        <label>{strings.org.address}<input value={form.address ?? ""} onChange={(e) => setForm({ ...form, address: e.target.value })} /></label>
        <button type="submit">{editing ? strings.common.save : strings.org.create}</button>
        {editing ? <button type="button" onClick={() => { setEditing(null); setForm({ code: "", name: "", timezone: "UTC", address: "" }); }}>{strings.common.cancel}</button> : null}
      </form>
      <div className="ls-toolbar">
        <label className="ls-field ls-field--grow">{strings.common.search}<input value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <label className="ls-check"><input type="checkbox" checked={showArchived} onChange={(e) => setShowArchived(e.target.checked)} />{strings.org.archived}</label>
      </div>
      {list.isPending ? <p>{strings.common.loading}</p> : null}
      {list.isError ? <p>{strings.org.loadError}</p> : null}
      {list.data && list.data.items.length === 0 ? <p>{strings.org.empty}</p> : null}
      {list.data && list.data.items.length > 0 ? (
        <div className="ls-table-wrap"><table className="ls-table">
          <thead><tr><th>{strings.org.code}</th><th>{strings.org.name}</th><th>{strings.org.timezone}</th><th>{strings.common.status}</th><th>{strings.common.actions}</th></tr></thead>
          <tbody>
            {list.data.items.map((row: OrgRow) => (
              <tr key={row.id}>
                <td>{row.code}</td><td>{row.name}</td><td>{row.timezone}</td>
                <td>{row.archived_at ? strings.org.archived : strings.org.active}</td>
                <td>
                  <button type="button" onClick={() => startEdit(row)}>{strings.org.edit}</button>
                  <button type="button" onClick={() => void toggleArchive(row)}>{row.archived_at ? strings.org.restore : strings.org.archive}</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table></div>
      ) : null}
    </div>
  );
}
