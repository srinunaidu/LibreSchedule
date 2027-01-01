// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { availabilityApi, type Row } from "../../api/availability";
import { unwrap } from "../../api/problems";
import { Alert } from "../../components/Alert";
import { strings } from "../../i18n/strings";

type Mode = { kind: "onbehalf"; employeeId: number; canCreateDelete: boolean; canEdit: boolean } | { kind: "self"; canCreateDelete: boolean; canEdit: boolean };

type RuleDraft = { weekday: string; kind: string; start_time: string; end_time: string; fullDay: boolean };
type OverrideDraft = { date: string; kind: string; start_time: string; end_time: string; note: string; fullDay: boolean };

const emptyRule = (): RuleDraft => ({ weekday: "1", kind: "available", start_time: "", end_time: "", fullDay: true });
const emptyOverride = (): OverrideDraft => ({ date: "", kind: "unavailable", start_time: "", end_time: "", note: "", fullDay: true });

function fmtWindow(r: Row): string {
  if (!r.start_time || !r.end_time) return strings.availability.fullDay;
  return `${r.start_time}–${r.end_time}`;
}

export function AvailabilityPanel({ mode }: { mode: Mode }) {
  const qc = useQueryClient();
  const key = mode.kind === "self" ? ["availability", "me"] : ["availability", "employee", mode.employeeId];
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ruleDraft, setRuleDraft] = useState<RuleDraft>(emptyRule());
  const [ovDraft, setOvDraft] = useState<OverrideDraft>(emptyOverride());
  const [editRuleId, setEditRuleId] = useState<number | null>(null);
  const [editRuleDraft, setEditRuleDraft] = useState<RuleDraft>(emptyRule());
  const [editOvId, setEditOvId] = useState<number | null>(null);
  const [editOvDraft, setEditOvDraft] = useState<OverrideDraft>(emptyOverride());

  const rulesQ = useQuery({
    queryKey: [...key, "rules"],
    queryFn: () => (mode.kind === "self" ? availabilityApi.listMyRules() : availabilityApi.listRules(mode.employeeId)).then(unwrap),
  });
  const overridesQ = useQuery({
    queryKey: [...key, "overrides"],
    queryFn: () => (mode.kind === "self" ? availabilityApi.listMyOverrides() : availabilityApi.listOverrides(mode.employeeId)).then(unwrap),
  });

  function ruleBody(d: RuleDraft) {
    return { weekday: Number(d.weekday), kind: d.kind, start_time: d.fullDay ? null : d.start_time || null, end_time: d.fullDay ? null : d.end_time || null };
  }
  function ovBody(d: OverrideDraft) {
    return { date: d.date, kind: d.kind, start_time: d.fullDay ? null : d.start_time || null, end_time: d.fullDay ? null : d.end_time || null, note: d.note || null };
  }

  async function createRule(e: React.FormEvent) {
    e.preventDefault(); setMsg(null); setErr(null);
    const res = mode.kind === "self" ? await availabilityApi.createMyRule(ruleBody(ruleDraft)) : await availabilityApi.createRule(mode.employeeId, ruleBody(ruleDraft));
    if (res.ok) { setMsg(strings.availability.saved); setRuleDraft(emptyRule()); await qc.invalidateQueries({ queryKey: [...key, "rules"] }); }
    else setErr(res.error.detail);
  }
  async function saveRule(id: number) {
    setMsg(null); setErr(null);
    const res = mode.kind === "self" ? await availabilityApi.updateMyRule(id, ruleBody(editRuleDraft)) : await availabilityApi.updateRule(mode.employeeId, id, ruleBody(editRuleDraft));
    if (res.ok) { setMsg(strings.availability.saved); setEditRuleId(null); await qc.invalidateQueries({ queryKey: [...key, "rules"] }); }
    else setErr(res.error.detail);
  }
  async function removeRule(id: number) {
    setMsg(null); setErr(null);
    const res = mode.kind === "self" ? await availabilityApi.deleteMyRule(id) : await availabilityApi.deleteRule(mode.employeeId, id);
    if (res.ok) { setMsg(strings.availability.deleted); await qc.invalidateQueries({ queryKey: [...key, "rules"] }); }
    else setErr(res.error.detail);
  }

  async function createOverride(e: React.FormEvent) {
    e.preventDefault(); setMsg(null); setErr(null);
    const res = mode.kind === "self" ? await availabilityApi.createMyOverride(ovBody(ovDraft)) : await availabilityApi.createOverride(mode.employeeId, ovBody(ovDraft));
    if (res.ok) { setMsg(strings.availability.saved); setOvDraft(emptyOverride()); await qc.invalidateQueries({ queryKey: [...key, "overrides"] }); }
    else setErr(res.error.detail);
  }
  async function saveOverride(id: number) {
    setMsg(null); setErr(null);
    const res = mode.kind === "self" ? await availabilityApi.updateMyOverride(id, ovBody(editOvDraft)) : await availabilityApi.updateOverride(mode.employeeId, id, ovBody(editOvDraft));
    if (res.ok) { setMsg(strings.availability.saved); setEditOvId(null); await qc.invalidateQueries({ queryKey: [...key, "overrides"] }); }
    else setErr(res.error.detail);
  }
  async function removeOverride(id: number) {
    setMsg(null); setErr(null);
    const res = mode.kind === "self" ? await availabilityApi.deleteMyOverride(id) : await availabilityApi.deleteOverride(mode.employeeId, id);
    if (res.ok) { setMsg(strings.availability.deleted); await qc.invalidateQueries({ queryKey: [...key, "overrides"] }); }
    else setErr(res.error.detail);
  }

  if (rulesQ.isPending || overridesQ.isPending) return <p>{strings.common.loading}</p>;
  if (rulesQ.isError || overridesQ.isError) return <Alert kind="error">{strings.availability.loadError}</Alert>;

  const rules = (rulesQ.data ?? []) as Row[];
  const overrides = (overridesQ.data ?? []) as Row[];
  const weekdayName = (w: number) => strings.availability.weekdays[w - 1] ?? String(w);

  return (
    <div className="ls-page-stack">
      {msg ? <Alert kind="info">{msg}</Alert> : null}
      {err ? <Alert kind="error">{err}</Alert> : null}
      {!mode.canCreateDelete && mode.canEdit ? <p>{strings.availability.readOnly}</p> : null}

      <h3>{strings.availability.rules}</h3>
      {mode.canCreateDelete ? (
        <form className="ls-form-grid" onSubmit={createRule} aria-label={strings.availability.addRule}>
          <label>{strings.availability.weekday}
            <select value={ruleDraft.weekday} onChange={(e) => setRuleDraft({ ...ruleDraft, weekday: e.target.value })}>
              {strings.availability.weekdays.map((name, i) => <option key={i + 1} value={i + 1}>{name}</option>)}
            </select>
          </label>
          <label>{strings.availability.kind}
            <select value={ruleDraft.kind} onChange={(e) => setRuleDraft({ ...ruleDraft, kind: e.target.value })}>
              <option value="available">{strings.availability.available}</option>
              <option value="unavailable">{strings.availability.unavailable}</option>
            </select>
          </label>
          <label><input type="checkbox" checked={ruleDraft.fullDay} onChange={(e) => setRuleDraft({ ...ruleDraft, fullDay: e.target.checked })} /> {strings.availability.fullDay}</label>
          {!ruleDraft.fullDay ? (
            <>
              <label>{strings.availability.startTime}<input type="time" value={ruleDraft.start_time} onChange={(e) => setRuleDraft({ ...ruleDraft, start_time: e.target.value })} required /></label>
              <label>{strings.availability.endTime}<input type="time" value={ruleDraft.end_time} onChange={(e) => setRuleDraft({ ...ruleDraft, end_time: e.target.value })} required /></label>
            </>
          ) : null}
          <button type="submit">{strings.availability.addRule}</button>
        </form>
      ) : null}

      {rules.length === 0 ? <p>{strings.availability.noRules}</p> : (
        <div className="ls-table-wrap"><table className="ls-table">
          <thead><tr><th>{strings.availability.weekday}</th><th>{strings.availability.kind}</th><th>{strings.availability.startTime}/{strings.availability.endTime}</th><th>{strings.common.actions}</th></tr></thead>
          <tbody>
            {rules.map((r) => (
              <tr key={r.id}>
                {editRuleId === r.id ? (
                  <>
                    <td>
                      <select aria-label={strings.availability.weekday} value={editRuleDraft.weekday} onChange={(e) => setEditRuleDraft({ ...editRuleDraft, weekday: e.target.value })}>
                        {strings.availability.weekdays.map((name, i) => <option key={i + 1} value={i + 1}>{name}</option>)}
                      </select>
                    </td>
                    <td>
                      <select aria-label={strings.availability.kind} value={editRuleDraft.kind} onChange={(e) => setEditRuleDraft({ ...editRuleDraft, kind: e.target.value })}>
                        <option value="available">{strings.availability.available}</option>
                        <option value="unavailable">{strings.availability.unavailable}</option>
                      </select>
                    </td>
                    <td>
                      <label><input type="checkbox" checked={editRuleDraft.fullDay} onChange={(e) => setEditRuleDraft({ ...editRuleDraft, fullDay: e.target.checked })} /> {strings.availability.fullDay}</label>
                      {!editRuleDraft.fullDay ? (
                        <>
                          <input aria-label={strings.availability.startTime} type="time" value={editRuleDraft.start_time} onChange={(e) => setEditRuleDraft({ ...editRuleDraft, start_time: e.target.value })} />
                          <input aria-label={strings.availability.endTime} type="time" value={editRuleDraft.end_time} onChange={(e) => setEditRuleDraft({ ...editRuleDraft, end_time: e.target.value })} />
                        </>
                      ) : null}
                    </td>
                    <td>
                      <button type="button" onClick={() => void saveRule(r.id)}>{strings.common.save}</button>
                      <button type="button" onClick={() => setEditRuleId(null)}>{strings.availability.cancel}</button>
                    </td>
                  </>
                ) : (
                  <>
                    <td>{weekdayName(r.weekday)}</td>
                    <td>{r.kind === "available" ? strings.availability.available : strings.availability.unavailable}</td>
                    <td>{fmtWindow(r)}</td>
                    <td>
                      {mode.canEdit ? <button type="button" onClick={() => { setEditRuleId(r.id); setEditRuleDraft({ weekday: String(r.weekday), kind: r.kind, start_time: r.start_time ?? "", end_time: r.end_time ?? "", fullDay: !r.start_time }); }}>{strings.availability.edit}</button> : null}
                      {mode.canCreateDelete ? <button type="button" onClick={() => void removeRule(r.id)}>{strings.availability.delete}</button> : null}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table></div>
      )}

      <h3>{strings.availability.overrides}</h3>
      {mode.canCreateDelete ? (
        <form className="ls-form-grid" onSubmit={createOverride} aria-label={strings.availability.addOverride}>
          <label>{strings.availability.date}<input type="date" value={ovDraft.date} onChange={(e) => setOvDraft({ ...ovDraft, date: e.target.value })} required /></label>
          <label>{strings.availability.kind}
            <select value={ovDraft.kind} onChange={(e) => setOvDraft({ ...ovDraft, kind: e.target.value })}>
              <option value="available">{strings.availability.available}</option>
              <option value="unavailable">{strings.availability.unavailable}</option>
            </select>
          </label>
          <label><input type="checkbox" checked={ovDraft.fullDay} onChange={(e) => setOvDraft({ ...ovDraft, fullDay: e.target.checked })} /> {strings.availability.fullDay}</label>
          {!ovDraft.fullDay ? (
            <>
              <label>{strings.availability.startTime}<input type="time" value={ovDraft.start_time} onChange={(e) => setOvDraft({ ...ovDraft, start_time: e.target.value })} required /></label>
              <label>{strings.availability.endTime}<input type="time" value={ovDraft.end_time} onChange={(e) => setOvDraft({ ...ovDraft, end_time: e.target.value })} required /></label>
            </>
          ) : null}
          <label>{strings.availability.note}<input type="text" value={ovDraft.note} onChange={(e) => setOvDraft({ ...ovDraft, note: e.target.value })} maxLength={2000} /></label>
          <button type="submit">{strings.availability.addOverride}</button>
        </form>
      ) : null}

      {overrides.length === 0 ? <p>{strings.availability.noOverrides}</p> : (
        <div className="ls-table-wrap"><table className="ls-table">
          <thead><tr><th>{strings.availability.date}</th><th>{strings.availability.kind}</th><th>{strings.availability.startTime}/{strings.availability.endTime}</th><th>{strings.availability.note}</th><th>{strings.common.actions}</th></tr></thead>
          <tbody>
            {overrides.map((o) => (
              <tr key={o.id}>
                {editOvId === o.id ? (
                  <>
                    <td><input aria-label={strings.availability.date} type="date" value={editOvDraft.date} onChange={(e) => setEditOvDraft({ ...editOvDraft, date: e.target.value })} /></td>
                    <td>
                      <select aria-label={strings.availability.kind} value={editOvDraft.kind} onChange={(e) => setEditOvDraft({ ...editOvDraft, kind: e.target.value })}>
                        <option value="available">{strings.availability.available}</option>
                        <option value="unavailable">{strings.availability.unavailable}</option>
                      </select>
                    </td>
                    <td>
                      <label><input type="checkbox" checked={editOvDraft.fullDay} onChange={(e) => setEditOvDraft({ ...editOvDraft, fullDay: e.target.checked })} /> {strings.availability.fullDay}</label>
                      {!editOvDraft.fullDay ? (<><input aria-label={strings.availability.startTime} type="time" value={editOvDraft.start_time} onChange={(e) => setEditOvDraft({ ...editOvDraft, start_time: e.target.value })} /><input aria-label={strings.availability.endTime} type="time" value={editOvDraft.end_time} onChange={(e) => setEditOvDraft({ ...editOvDraft, end_time: e.target.value })} /></>) : null}
                    </td>
                    <td><input aria-label={strings.availability.note} type="text" value={editOvDraft.note} onChange={(e) => setEditOvDraft({ ...editOvDraft, note: e.target.value })} /></td>
                    <td>
                      <button type="button" onClick={() => void saveOverride(o.id)}>{strings.common.save}</button>
                      <button type="button" onClick={() => setEditOvId(null)}>{strings.availability.cancel}</button>
                    </td>
                  </>
                ) : (
                  <>
                    <td>{o.date}</td>
                    <td>{o.kind === "available" ? strings.availability.available : strings.availability.unavailable}</td>
                    <td>{fmtWindow(o)}</td>
                    <td>{o.note ?? ""}</td>
                    <td>
                      {mode.canEdit ? <button type="button" onClick={() => { setEditOvId(o.id); setEditOvDraft({ date: o.date, kind: o.kind, start_time: o.start_time ?? "", end_time: o.end_time ?? "", note: o.note ?? "", fullDay: !o.start_time }); }}>{strings.availability.edit}</button> : null}
                      {mode.canCreateDelete ? <button type="button" onClick={() => void removeOverride(o.id)}>{strings.availability.delete}</button> : null}
                    </td>
                  </>
                )}
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </div>
  );
}
