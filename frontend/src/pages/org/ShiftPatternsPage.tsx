// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { orgApi, type OrgRow } from "../../api/org";
import { Alert } from "../../components/Alert";
import { ImportLink } from "../../components/ImportLink";
import { PageHeader } from "../../components/PageHeader";
import { strings } from "../../i18n/strings";
import { unwrap } from "../../api/problems";

type Slot = { week_index: number; weekday: number; shift_template_id: number | null };

export function ShiftPatternsPage() {
  const qc = useQueryClient();
  const [form, setForm] = useState<OrgRow>({ site_id:"", team_id:"", code:"", name:"", cycle_weeks:1, anchor_date:"2026-01-05" });
  const [editing, setEditing] = useState<number|null>(null);
  const [selected, setSelected] = useState<number|null>(null);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [msg,setMsg]=useState<string|null>(null); const [err,setErr]=useState<string|null>(null);
  const sites = useQuery({ queryKey:["org","sites","all"], queryFn:()=>orgApi.list("sites",{page:1,page_size:100,archived:false}).then(unwrap)});
  const teams = useQuery({ queryKey:["org","teams","all"], queryFn:()=>orgApi.list("teams",{page:1,page_size:100,archived:false}).then(unwrap)});
  const templates = useQuery({ queryKey:["org","shift-templates","all"], queryFn:()=>orgApi.list("shift-templates",{page:1,page_size:100,archived:false}).then(unwrap)});
  const list = useQuery({ queryKey:["org","shift-patterns"], queryFn:()=>orgApi.list("shift-patterns",{page:1,page_size:100,archived:false}).then(unwrap)});

  async function save(e: React.FormEvent){ e.preventDefault(); setMsg(null); setErr(null);
    const body = { site_id:Number(form.site_id), team_id: form.team_id===""?null:Number(form.team_id), code:form.code, name:form.name, cycle_weeks:Number(form.cycle_weeks), anchor_date:form.anchor_date };
    const res = editing ? await orgApi.update("shift-patterns", editing, body) : await orgApi.create("shift-patterns", body);
    if(res.ok){ setMsg(strings.org.saved); setEditing(null); await qc.invalidateQueries({queryKey:["org","shift-patterns"]}); } else setErr(res.error.detail);
  }
  async function toggleArchive(row:OrgRow){ const res = row.archived_at? await orgApi.restore("shift-patterns", row.id): await orgApi.archive("shift-patterns", row.id); if(res.ok){ setMsg(row.archived_at?strings.org.restoredMsg:strings.org.archivedMsg); await qc.invalidateQueries({queryKey:["org","shift-patterns"]}); } else setErr(res.error.detail); }

  async function loadSlots(patternId:number){ setSelected(patternId); setErr(null); const res = await orgApi.listSlots(patternId); if(res.ok) setSlots(res.data as Slot[]); else setErr(res.error.detail); }
  function updateSlot(i:number, patch: Partial<Slot>){ setSlots((prev)=>prev.map((s,idx)=>idx===i?{...s,...patch}:s)); }
  function addSlot(){ setSlots((prev)=>[...prev,{week_index:0, weekday:1, shift_template_id:null}]); }
  async function saveSlots(){ if(selected==null) return; setMsg(null); setErr(null); const res = await orgApi.replaceSlots(selected, slots.map(s=>({week_index:Number(s.week_index), weekday:Number(s.weekday), shift_template_id: s.shift_template_id==null?null:Number(s.shift_template_id)}))); if(res.ok){ setMsg(strings.org.saved); setSlots(res.data as Slot[]);} else setErr(res.error.detail); }

  return <div className="ls-page-stack">
    <PageHeader title={strings.org.shiftPatternsTitle} actions={<ImportLink type="shift_patterns" />} />
    {msg?<Alert kind="info">{msg}</Alert>:null}{err?<Alert kind="error">{err}</Alert>:null}
    <form className="ls-form-grid" onSubmit={save} aria-label={strings.org.shiftPatternsTitle}>
      <label>{strings.org.site}<select value={form.site_id} onChange={(e)=>setForm({...form,site_id:e.target.value})} required><option value="">{strings.org.site}</option>{(sites.data?.items??[]).map((s:OrgRow)=><option key={s.id} value={s.id}>{s.code}</option>)}</select></label>
      <label>{strings.org.team}<select value={form.team_id} onChange={(e)=>setForm({...form,team_id:e.target.value})}><option value="">{strings.org.off}</option>{(teams.data?.items??[]).map((s:OrgRow)=><option key={s.id} value={s.id}>{s.code}</option>)}</select></label>
      <label>{strings.org.code}<input value={form.code} onChange={(e)=>setForm({...form,code:e.target.value})} required /></label>
      <label>{strings.org.name}<input value={form.name} onChange={(e)=>setForm({...form,name:e.target.value})} required /></label>
      <label>{strings.org.cycleWeeks}<input type="number" min={1} max={8} value={form.cycle_weeks} onChange={(e)=>setForm({...form,cycle_weeks:Number(e.target.value)})} required /></label>
      <label>{strings.org.anchorDate}<input type="date" value={form.anchor_date} onChange={(e)=>setForm({...form,anchor_date:e.target.value})} required /></label>
      <button type="submit">{editing?strings.common.save:strings.org.create}</button>
    </form>
    {list.isPending ? <p>{strings.common.loading}</p> : null}
    {list.isError ? <p>{strings.org.loadError}</p> : null}
    {list.data && list.data.items.length === 0 ? <p>{strings.org.empty}</p> : null}
    {list.data && list.data.items.length > 0 ? <div className="ls-table-wrap"><table className="ls-table"><thead><tr><th>{strings.org.code}</th><th>{strings.org.name}</th><th>{strings.org.cycleWeeks}</th><th>{strings.common.status}</th><th>{strings.common.actions}</th></tr></thead><tbody>
      {list.data.items.map((row:OrgRow)=>(<tr key={row.id}><td>{row.code}</td><td>{row.name}</td><td>{row.cycle_weeks}</td><td>{row.archived_at?strings.org.archived:strings.org.active}</td><td>
        <button type="button" onClick={()=>{setEditing(row.id); setForm({site_id:String(row.site_id), team_id: row.team_id==null?"":String(row.team_id), code:row.code,name:row.name,cycle_weeks:row.cycle_weeks,anchor_date:row.anchor_date});}}>{strings.org.edit}</button>
        <button type="button" onClick={()=>void toggleArchive(row)}>{row.archived_at?strings.org.restore:strings.org.archive}</button>
        <button type="button" onClick={()=>void loadSlots(row.id)}>{strings.org.slots}</button>
      </td></tr>))}
    </tbody></table></div> : null}

    {selected!=null ? <div className="ls-panel ls-page-stack">
      <h3>{strings.org.slots}</h3>
      <button className="ls-button ls-button--secondary ls-button--sm" type="button" onClick={addSlot}>{strings.org.addSlot}</button>
      <div className="ls-table-wrap"><table className="ls-table"><thead><tr><th>{strings.org.weekIndex}</th><th>{strings.org.weekday}</th><th>{strings.org.template}</th></tr></thead><tbody>
        {slots.map((s,i)=>(<tr key={`${i}-${s.week_index}-${s.weekday}`}>
          <td><input type="number" min={0} value={s.week_index} onChange={(e)=>updateSlot(i,{week_index:Number(e.target.value)})} /></td>
          <td><input type="number" min={1} max={7} value={s.weekday} onChange={(e)=>updateSlot(i,{weekday:Number(e.target.value)})} /></td>
          <td><select value={s.shift_template_id ?? ""} onChange={(e)=>updateSlot(i,{shift_template_id: e.target.value===""?null:Number(e.target.value)})}><option value="">{strings.org.off}</option>{(templates.data?.items??[]).map((t:OrgRow)=><option key={t.id} value={t.id}>{t.code}</option>)}</select></td>
        </tr>))}
      </tbody></table></div>
      <button className="ls-button ls-button--primary" type="button" onClick={()=>void saveSlots()}>{strings.org.saveSlots}</button>
    </div> : null}
  </div>;
}
