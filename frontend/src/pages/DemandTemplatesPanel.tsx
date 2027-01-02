// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useState } from "react";
import { demandApi, type DemandTemplate, type DemandTemplateApplyResult } from "../api/demand";
import { Button } from "../components/ui/Button";
import { strings } from "../i18n/strings";

type Props = {
  siteId: number | "";
  teamId: number | "";
  canEdit: boolean;
  onApplied: () => void;
};

type RowDraft = {
  day_of_week: number;
  job_role_id: string;
  shift_block_id: string;
  interval_start_minutes: string; // "" = daily
  required_headcount: string;
};

const emptyRow = (): RowDraft => ({
  day_of_week: 0,
  job_role_id: "",
  shift_block_id: "",
  interval_start_minutes: "",
  required_headcount: "0",
});

export function DemandTemplatesPanel({ siteId, teamId, canEdit, onApplied }: Props) {
  const [templates, setTemplates] = useState<DemandTemplate[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [rows, setRows] = useState<RowDraft[]>([emptyRow()]);
  const [applyId, setApplyId] = useState<number | "">("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [applyResult, setApplyResult] = useState<DemandTemplateApplyResult | null>(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    if (siteId === "" || teamId === "") { setTemplates([]); return; }
    setLoading(true);
    setError(null);
    const res = await demandApi.listTemplates({ site_id: siteId, team_id: teamId, page: 1, page_size: 100 });
    if (res.ok) setTemplates(res.data.items);
    else setError((res.error as any)?.status === 403 ? strings.demand.templatesNoPermission : strings.demand.templatesLoadError);
    setLoading(false);
  }

  useEffect(() => { void load(); }, [siteId, teamId]); // eslint-disable-line react-hooks/exhaustive-deps

  function updateRow(i: number, patch: Partial<RowDraft>) {
    setRows((prev) => prev.map((r, idx) => (idx === i ? { ...r, ...patch } : r)));
  }

  async function createTemplate() {
    if (siteId === "" || teamId === "") return;
    if (!name.trim()) { setError(strings.demand.templateNameRequired); return; }
    const parsed = rows.map((r) => ({
      day_of_week: Number(r.day_of_week),
      job_role_id: Number(r.job_role_id),
      shift_block_id: Number(r.shift_block_id),
      interval_start_minutes: r.interval_start_minutes === "" ? null : Number(r.interval_start_minutes),
      required_headcount: Number(r.required_headcount),
    }));
    if (parsed.some((r) => !Number.isFinite(r.job_role_id) || r.job_role_id <= 0 || !Number.isFinite(r.shift_block_id) || r.shift_block_id <= 0)) {
      setError(strings.demand.templateRowError);
      return;
    }
    setBusy(true); setError(null); setNotice(null);
    const res = await demandApi.createTemplate({ site_id: Number(siteId), team_id: Number(teamId), name: name.trim(), rows: parsed });
    if (res.ok) { setNotice(strings.demand.templateCreated); setName(""); setRows([emptyRow()]); await load(); }
    else setError(strings.demand.templateCreateError);
    setBusy(false);
  }

  async function archiveTemplate(id: number) {
    setBusy(true); setError(null); setNotice(null);
    const res = await demandApi.archiveTemplate(id);
    if (res.ok) { setNotice(strings.demand.templateArchived); await load(); }
    else setError(strings.demand.templateArchiveError);
    setBusy(false);
  }

  async function runApply(dryRun: boolean) {
    if (applyId === "" || !dateFrom || !dateTo) { setError(strings.demand.templateSelectRequired); return; }
    setBusy(true); setError(null); setNotice(null);
    const res = await demandApi.applyTemplate(Number(applyId), { date_from: dateFrom, date_to: dateTo, dry_run: dryRun });
    if (res.ok) {
      setApplyResult(res.data);
      setNotice(dryRun ? strings.demand.templateDryRunDone : strings.demand.templateApplied);
      if (!dryRun) onApplied();
    } else {
      setError(strings.demand.templateApplyError);
    }
    setBusy(false);
  }

  const canUse = canEdit && siteId !== "" && teamId !== "";

  return (
    <details className="ls-panel" style={{ marginTop: 12 }}>
      <summary style={{ cursor: "pointer", fontWeight: 600 }}>{strings.demand.templates}</summary>
      <div style={{ marginTop: 8, display: "grid", gap: 12 }}>
        {error ? <p role="alert" className="ls-error">{error}</p> : null}
        {notice ? <p className="ls-notice">{notice}</p> : null}
        {!canUse ? <p className="ls-muted">{strings.demand.templatesNeedContext}</p> : null}

        <div>
          <strong>{strings.demand.templates}</strong>
          {loading ? <p className="ls-muted">{strings.demand.templatesLoading}</p> : null}
          {!loading && templates.length === 0 ? <p className="ls-muted">{strings.demand.templatesEmpty}</p> : null}
          {templates.length > 0 ? (
            <table className="ls-table" style={{ marginTop: 6 }}>
              <thead><tr><th>{strings.demand.templateName}</th><th>{strings.demand.templateActive}</th><th>{strings.demand.templateRows}</th><th>{strings.demand.templateActions}</th></tr></thead>
              <tbody>
                {templates.map((t) => (
                  <tr key={t.id}>
                    <td>{t.name}</td>
                    <td>{t.active ? "yes" : "no"}</td>
                    <td>{t.rows.length}</td>
                    <td>
                      {canEdit && t.active ? <Button variant="secondary" onClick={() => void archiveTemplate(t.id)} disabled={busy}>{strings.demand.templateArchive}</Button> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
        </div>

        <div style={{ display: "grid", gap: 8 }}>
          <strong>{strings.demand.templateCreate}</strong>
          <label className="ls-field">
            <span className="ls-label">{strings.demand.templateName}</span>
            <input className="ls-input" value={name} onChange={(e) => setName(e.target.value)} placeholder={strings.demand.templateNamePlaceholder} disabled={!canUse || busy} />
          </label>
          {rows.map((r, i) => (
            <div key={i} style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
              <label className="ls-field"><span className="ls-label">{strings.demand.templateDay}</span>
                <input className="ls-input ls-w-6rem" type="number" min={0} max={6} value={r.day_of_week} onChange={(e) => updateRow(i, { day_of_week: Number(e.target.value) })} disabled={!canUse || busy} />
              </label>
              <label className="ls-field"><span className="ls-label">{strings.demand.templateRoleId}</span>
                <input className="ls-input ls-w-6rem" type="number" min={1} value={r.job_role_id} onChange={(e) => updateRow(i, { job_role_id: e.target.value })} disabled={!canUse || busy} />
              </label>
              <label className="ls-field"><span className="ls-label">{strings.demand.templateBlockId}</span>
                <input className="ls-input ls-w-6rem" type="number" min={1} value={r.shift_block_id} onChange={(e) => updateRow(i, { shift_block_id: e.target.value })} disabled={!canUse || busy} />
              </label>
              <label className="ls-field"><span className="ls-label">{strings.demand.templateInterval}</span>
                <input className="ls-input ls-w-6rem" type="number" min={0} max={1410} step={30} value={r.interval_start_minutes} onChange={(e) => updateRow(i, { interval_start_minutes: e.target.value })} disabled={!canUse || busy} />
              </label>
              <label className="ls-field"><span className="ls-label">{strings.demand.templateHeadcount}</span>
                <input className="ls-input ls-w-6rem" type="number" min={0} max={1000} value={r.required_headcount} onChange={(e) => updateRow(i, { required_headcount: e.target.value })} disabled={!canUse || busy} />
              </label>
              <Button variant="secondary" onClick={() => setRows((prev) => prev.filter((_, idx) => idx !== i))} disabled={!canUse || busy || rows.length === 1}>{strings.demand.templateRemoveRow}</Button>
            </div>
          ))}
          <div style={{ display: "flex", gap: 8 }}>
            <Button variant="secondary" onClick={() => setRows((prev) => [...prev, emptyRow()])} disabled={!canUse || busy}>{strings.demand.templateAddRow}</Button>
            <Button onClick={() => void createTemplate()} disabled={!canUse || busy}>{strings.demand.templateCreate}</Button>
          </div>
        </div>

        <div style={{ display: "grid", gap: 8 }}>
          <strong>{strings.demand.templateApply}</strong>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end" }}>
            <label className="ls-field"><span className="ls-label">{strings.demand.templateSelect}</span>
              <select className="ls-select" value={applyId} onChange={(e) => setApplyId(e.target.value ? Number(e.target.value) : "")} disabled={!canUse || busy}>
                <option value="">{strings.demand.templateSelectPlaceholder}</option>
                {templates.filter((t) => t.active).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
              </select>
            </label>
            <label className="ls-field"><span className="ls-label">{strings.demand.templateDateFrom}</span>
              <input className="ls-input" type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} disabled={!canUse || busy} />
            </label>
            <label className="ls-field"><span className="ls-label">{strings.demand.templateDateTo}</span>
              <input className="ls-input" type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} disabled={!canUse || busy} />
            </label>
            <Button variant="secondary" onClick={() => void runApply(true)} disabled={!canUse || busy}>{strings.demand.templateDryRun}</Button>
            <Button onClick={() => void runApply(false)} disabled={!canUse || busy}>{strings.demand.templateConfirmApply}</Button>
          </div>
          {applyResult ? (
            <p className="ls-muted">
              {applyResult.dry_run ? strings.demand.templatePreview : strings.demand.templateAppliedLabel}: {applyResult.created} created, {applyResult.updated} updated, {applyResult.skipped} skipped
              {" "}({applyResult.daily_rows} daily / {applyResult.interval_rows} interval rows).
            </p>
          ) : null}
        </div>
      </div>
    </details>
  );
}
