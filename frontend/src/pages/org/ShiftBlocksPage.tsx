// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { orgApi, type OrgRow } from "../../api/org";
import { Alert } from "../../components/Alert";
import { ImportLink } from "../../components/ImportLink";
import { PageHeader } from "../../components/PageHeader";
import { strings } from "../../i18n/strings";
import { unwrap } from "../../api/problems";

export function ShiftBlocksPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState<OrgRow>({ site_id: "", code: "", name: "", window_start: "06:00", window_end: "14:00", sort_order: 0 });
  const [editing, setEditing] = useState<number | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const sites = useQuery({ queryKey: ["org","sites","all"], queryFn: () => orgApi.list("sites", { page:1, page_size:100, archived:false }).then(unwrap) });
  const list = useQuery({ queryKey: ["org", "shift-blocks"], queryFn: () => orgApi.list("shift-blocks", { page: 1, page_size: 100, archived:false }).then(unwrap) });
  async function save(e: React.FormEvent) {
    e.preventDefault(); setMsg(null); setErr(null);
    const body = { site_id: Number(form.site_id), code: form.code, name: form.name, window_start: form.window_start, window_end: form.window_end, sort_order: Number(form.sort_order) };
    const res = editing ? await orgApi.update("shift-blocks", editing, body) : await orgApi.create("shift-blocks", body);
    if (res.ok) { setMsg(strings.org.saved); setEditing(null); setForm({ site_id:"", code:"", name:"", window_start:"06:00", window_end:"14:00", sort_order:0 }); await qc.invalidateQueries({ queryKey:["org","shift-blocks"] }); } else setErr(res.error.detail);
  }
  async function toggleArchive(row: OrgRow) {
    const res = row.archived_at ? await orgApi.restore("shift-blocks", row.id) : await orgApi.archive("shift-blocks", row.id);
    if (res.ok) { setMsg(row.archived_at ? strings.org.restoredMsg : strings.org.archivedMsg); await qc.invalidateQueries({ queryKey:["org","shift-blocks"] }); } else setErr(res.error.detail);
  }
  return <div className="ls-page-stack">
    <PageHeader title={strings.org.shiftBlocksTitle} actions={<ImportLink type="shift_blocks" />} />
    {msg ? <Alert kind="info">{msg}</Alert> : null}
    {err ? <Alert kind="error">{err}</Alert> : null}
    <form className="ls-form-grid" onSubmit={save} aria-label={strings.org.shiftBlocksTitle}>
      <label>{strings.org.site}<select value={form.site_id} onChange={(e)=>setForm({...form,site_id:e.target.value})} required><option value="">{strings.org.site}</option>{(sites.data?.items??[]).map((s:OrgRow)=><option key={s.id} value={s.id}>{s.code}</option>)}</select></label>
      <label>{strings.org.code}<input value={form.code} onChange={(e)=>setForm({...form,code:e.target.value})} required /></label>
      <label>{strings.org.name}<input value={form.name} onChange={(e)=>setForm({...form,name:e.target.value})} required /></label>
      <label>{strings.org.windowStart}<input type="time" value={form.window_start} onChange={(e)=>setForm({...form,window_start:e.target.value})} required /></label>
      <label>{strings.org.windowEnd}<input type="time" value={form.window_end} onChange={(e)=>setForm({...form,window_end:e.target.value})} required /></label>
      <label>{strings.org.sortOrder}<input type="number" value={form.sort_order} onChange={(e)=>setForm({...form,sort_order:Number(e.target.value)})} /></label>
      <button type="submit">{editing ? strings.common.save : strings.org.create}</button>
      {editing ? <button type="button" onClick={()=>{setEditing(null);}}>{strings.common.cancel}</button> : null}
    </form>
    {list.isPending ? <p>{strings.common.loading}</p> : null}
    {list.isError ? <p>{strings.org.loadError}</p> : null}
    {list.data && list.data.items.length === 0 ? <p>{strings.org.empty}</p> : null}
    {list.data && list.data.items.length > 0 ? <div className="ls-table-wrap"><table className="ls-table"><thead><tr><th>{strings.org.site}</th><th>{strings.org.code}</th><th>{strings.org.name}</th><th>{strings.org.windowStart}</th><th>{strings.org.windowEnd}</th><th>{strings.common.status}</th><th>{strings.common.actions}</th></tr></thead><tbody>
      {list.data.items.map((row:OrgRow)=>(<tr key={row.id}><td>{row.site_id}</td><td>{row.code}</td><td>{row.name}</td><td>{row.window_start}</td><td>{row.window_end}</td><td>{row.archived_at?strings.org.archived:strings.org.active}</td><td><button type="button" onClick={()=>{setEditing(row.id); setForm({site_id:String(row.site_id),code:row.code,name:row.name,window_start:row.window_start,window_end:row.window_end,sort_order:row.sort_order});}}>{strings.org.edit}</button> <button type="button" onClick={()=>void toggleArchive(row)}>{row.archived_at?strings.org.restore:strings.org.archive}</button></td></tr>))}
    </tbody></table></div> : null}
  </div>;
}
