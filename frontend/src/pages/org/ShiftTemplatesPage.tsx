// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { orgApi, type OrgRow } from "../../api/org";
import { Alert } from "../../components/Alert";
import { ImportLink } from "../../components/ImportLink";
import { PageHeader } from "../../components/PageHeader";
import { strings } from "../../i18n/strings";
import { unwrap } from "../../api/problems";

export function ShiftTemplatesPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState<OrgRow>({ site_id:"", shift_block_id:"", code:"", name:"", start_time:"09:00", end_time:"17:00", duration_minutes:480, break_minutes:0, crosses_midnight:false, required_skill_id:"" });
  const [editing, setEditing] = useState<number|null>(null);
  const [msg,setMsg]=useState<string|null>(null); const [err,setErr]=useState<string|null>(null);
  const sites = useQuery({ queryKey:["org","sites","all"], queryFn:()=>orgApi.list("sites",{page:1,page_size:100,archived:false}).then(unwrap)});
  const blocks = useQuery({ queryKey:["org","shift-blocks","all"], queryFn:()=>orgApi.list("shift-blocks",{page:1,page_size:100,archived:false}).then(unwrap)});
  const skills = useQuery({ queryKey:["org","skills","all"], queryFn:()=>orgApi.list("skills",{page:1,page_size:100,archived:false}).then(unwrap)});
  const list = useQuery({ queryKey:["org","shift-templates"], queryFn:()=>orgApi.list("shift-templates",{page:1,page_size:100,archived:false}).then(unwrap)});
  async function save(e: React.FormEvent){ e.preventDefault(); setMsg(null); setErr(null);
    const body = { site_id:Number(form.site_id), shift_block_id:Number(form.shift_block_id), code:form.code, name:form.name, start_time:form.start_time, end_time:form.end_time, duration_minutes:Number(form.duration_minutes), break_minutes:Number(form.break_minutes), crosses_midnight:Boolean(form.crosses_midnight), required_skill_id: form.required_skill_id===""?null:Number(form.required_skill_id) };
    const res = editing ? await orgApi.update("shift-templates", editing, body) : await orgApi.create("shift-templates", body);
    if(res.ok){ setMsg(strings.org.saved); setEditing(null); await qc.invalidateQueries({queryKey:["org","shift-templates"]}); } else setErr(res.error.detail);
  }
  async function toggleArchive(row:OrgRow){ const res = row.archived_at? await orgApi.restore("shift-templates", row.id): await orgApi.archive("shift-templates", row.id); if(res.ok){ setMsg(row.archived_at?strings.org.restoredMsg:strings.org.archivedMsg); await qc.invalidateQueries({queryKey:["org","shift-templates"]}); } else setErr(res.error.detail); }
  return <div className="ls-page-stack">
    <PageHeader title={strings.org.shiftTemplatesTitle} actions={<ImportLink type="shift_templates" />} />
    {msg?<Alert kind="info">{msg}</Alert>:null}{err?<Alert kind="error">{err}</Alert>:null}
    <form className="ls-form-grid" onSubmit={save} aria-label={strings.org.shiftTemplatesTitle}>
      <label>{strings.org.site}<select value={form.site_id} onChange={(e)=>setForm({...form,site_id:e.target.value})} required><option value="">{strings.org.site}</option>{(sites.data?.items??[]).map((s:OrgRow)=><option key={s.id} value={s.id}>{s.code}</option>)}</select></label>
      <label>{strings.org.shiftBlock}<select value={form.shift_block_id} onChange={(e)=>setForm({...form,shift_block_id:e.target.value})} required><option value="">{strings.org.shiftBlock}</option>{(blocks.data?.items??[]).map((s:OrgRow)=><option key={s.id} value={s.id}>{s.code}</option>)}</select></label>
      <label>{strings.org.code}<input value={form.code} onChange={(e)=>setForm({...form,code:e.target.value})} required /></label>
      <label>{strings.org.name}<input value={form.name} onChange={(e)=>setForm({...form,name:e.target.value})} required /></label>
      <label>{strings.org.startTime}<input type="time" value={form.start_time} onChange={(e)=>setForm({...form,start_time:e.target.value})} required /></label>
      <label>{strings.org.endTime}<input type="time" value={form.end_time} onChange={(e)=>setForm({...form,end_time:e.target.value})} required /></label>
      <label>{strings.org.durationMinutes}<input type="number" value={form.duration_minutes} onChange={(e)=>setForm({...form,duration_minutes:Number(e.target.value)})} required /></label>
      <label>{strings.org.breakMinutes}<input type="number" value={form.break_minutes} onChange={(e)=>setForm({...form,break_minutes:Number(e.target.value)})} required /></label>
      <label><input type="checkbox" checked={!!form.crosses_midnight} onChange={(e)=>setForm({...form,crosses_midnight:e.target.checked})} />{strings.org.crossesMidnight}</label>
      <label>{strings.org.requiredSkill}<select value={form.required_skill_id} onChange={(e)=>setForm({...form,required_skill_id:e.target.value})}><option value="">{strings.org.off}</option>{(skills.data?.items??[]).map((s:OrgRow)=><option key={s.id} value={s.id}>{s.code}</option>)}</select></label>
      <button type="submit">{editing?strings.common.save:strings.org.create}</button>
    </form>
    {list.isPending ? <p>{strings.common.loading}</p> : null}
    {list.isError ? <p>{strings.org.loadError}</p> : null}
    {list.data && list.data.items.length === 0 ? <p>{strings.org.empty}</p> : null}
    {list.data && list.data.items.length > 0 ? <div className="ls-table-wrap"><table className="ls-table"><thead><tr><th>{strings.org.code}</th><th>{strings.org.name}</th><th>{strings.org.startTime}</th><th>{strings.org.endTime}</th><th>{strings.common.status}</th><th>{strings.common.actions}</th></tr></thead><tbody>
      {list.data.items.map((row:OrgRow)=>(<tr key={row.id}><td>{row.code}</td><td>{row.name}</td><td>{row.start_time}</td><td>{row.end_time}</td><td>{row.archived_at?strings.org.archived:strings.org.active}</td><td><button type="button" onClick={()=>{setEditing(row.id); setForm({...row, site_id:String(row.site_id), shift_block_id:String(row.shift_block_id), required_skill_id: row.required_skill_id==null?"":String(row.required_skill_id)});}}>{strings.org.edit}</button> <button type="button" onClick={()=>void toggleArchive(row)}>{row.archived_at?strings.org.restore:strings.org.archive}</button></td></tr>))}
    </tbody></table></div> : null}
  </div>;
}
