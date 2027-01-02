// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useMemo, useState } from "react";

import { asRoleCode } from "../api";
import { demandApi } from "../api/demand";
import { holidaysApi, type HolidayRow } from "../api/holidays";
import { orgApi } from "../api/org";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { ImportLink } from "../components/ImportLink";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Link } from "react-router";
import { Button } from "../components/ui";
import { strings } from "../i18n/strings";
import { DemandTemplatesPanel } from "./DemandTemplatesPanel";

type Opt = { id: number; name: string; code?: string; site_id?: number };

function isoWeekStart(d: Date): Date {
  const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const day = x.getUTCDay() || 7; // Mon=1..Sun=7
  if (day !== 1) x.setUTCDate(x.getUTCDate() - (day - 1));
  return x;
}

function fmtDate(d: Date): string {
  return d.toISOString().slice(0, 10);
}

function addDays(iso: string, days: number): string {
  const d = new Date(iso + "T00:00:00Z");
  d.setUTCDate(d.getUTCDate() + days);
  return fmtDate(d);
}

function weekDays(weekStart: string): string[] {
  return Array.from({ length: 7 }, (_, i) => addDays(weekStart, i));
}

function keyOf(teamId: number, roleId: number, blockId: number, date: string): string {
  return `${teamId}|${roleId}|${blockId}|${date}`;
}

function intervalKeyOf(
  teamId: number,
  roleId: number,
  blockId: number,
  date: string,
  intervalStartMinutes: number,
): string {
  return `${teamId}|${roleId}|${blockId}|${date}|${intervalStartMinutes}`;
}

function fmtInterval(minutes: number): string {
  const h = Math.floor(minutes / 60) % 24;
  const m = minutes % 60;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function dayIntervalStarts(intervalMinutes: number): number[] {
  const out: number[] = [];
  for (let m = 0; m < 1440; m += intervalMinutes) out.push(m);
  return out;
}

export function DemandGridPage() {
  const { user } = useAuth();
  const role = user ? asRoleCode(user.role_code) : null;
  const canEdit = role === "admin" || role === "analyst";
  const t = strings.demand;

  const [sites, setSites] = useState<Opt[]>([]);
  const [teams, setTeams] = useState<Opt[]>([]);
  const [roles, setRoles] = useState<Opt[]>([]);
  const [blocks, setBlocks] = useState<Opt[]>([]);
  const [siteId, setSiteId] = useState<number | "">("");
  const [teamId, setTeamId] = useState<number | "">("");
  const [weekStart, setWeekStart] = useState(fmtDate(isoWeekStart(new Date())));

  const [holidays, setHolidays] = useState<HolidayRow[]>([]);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [dirty, setDirty] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(false);
  const [loadingRefs, setLoadingRefs] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const [fillValue, setFillValue] = useState("0");
  const [targetWeek, setTargetWeek] = useState("");
  const [copying, setCopying] = useState(false);

  const [mode, setMode] = useState<"daily" | "hourly">("daily");
  const [intervalMinutes, setIntervalMinutes] = useState<30 | 60>(60);
  const [intervalEdits, setIntervalEdits] = useState<Record<string, string>>({});
  const [intervalDirty, setIntervalDirty] = useState<Record<string, boolean>>({});
  const [generating, setGenerating] = useState(false);

  const days = useMemo(() => weekDays(weekStart), [weekStart]);

  useEffect(() => {
    void (async () => {
      setLoadingRefs(true);
      const [sitesRes, rolesRes] = await Promise.all([
        orgApi.list("sites", { page: 1, page_size: 200, archived: false }),
        orgApi.list("job-roles", { page: 1, page_size: 200, archived: false }),
      ]);
      if (sitesRes.ok) {
        const s = (sitesRes.data.items || []).map((x: any) => ({ id: x.id, name: x.name, code: x.code }));
        setSites(s);
        if (s.length > 0) setSiteId((prev) => (prev === "" ? s[0].id : prev));
      }
      if (rolesRes.ok) {
        setRoles((rolesRes.data.items || []).map((x: any) => ({ id: x.id, name: x.name, code: x.code })));
      }
      setLoadingRefs(false);
    })();
  }, []);

  useEffect(() => {
    if (siteId === "") {
      setTeams([]);
      setBlocks([]);
      setTeamId("");
      return;
    }
    void (async () => {
      const [teamsRes, blocksRes] = await Promise.all([
        orgApi.list("teams", { page: 1, page_size: 200, archived: false, site_id: siteId }),
        orgApi.list("shift-blocks", { page: 1, page_size: 200, archived: false, site_id: siteId }),
      ]);
      if (teamsRes.ok) {
        const tms = (teamsRes.data.items || []).map((x: any) => ({ id: x.id, name: x.name, code: x.code, site_id: x.site_id }));
        setTeams(tms);
        setTeamId((prev) => (tms.some((tm) => tm.id === prev) ? prev : (tms[0]?.id ?? "")));
      } else {
        setTeams([]);
        setTeamId("");
      }
      if (blocksRes.ok) {
        setBlocks((blocksRes.data.items || []).map((x: any) => ({ id: x.id, name: x.name, code: x.code, site_id: x.site_id })));
      } else {
        setBlocks([]);
      }
    })();
  }, [siteId]);

  const rowCombos = useMemo(() => {
    const combos: Array<{ role: Opt; block: Opt }> = [];
    for (const r of roles) {
      for (const b of blocks) combos.push({ role: r, block: b });
    }
    return combos;
  }, [roles, blocks]);

  const holidayByDate = useMemo(() => {
    const m = new Map<string, HolidayRow[]>();
    for (const h of holidays) {
      const arr = m.get(h.date) || [];
      arr.push(h);
      m.set(h.date, arr);
    }
    return m;
  }, [holidays]);

  async function loadGrid() {
    if (siteId === "" || teamId === "") return;
    setLoading(true);
    setError(null);
    setForbidden(false);
    setNotice(null);
    const dateFrom = days[0];
    const dateTo = days[6];
    const [demandRes, holRes] = await Promise.all([
      demandApi.list({ site_id: siteId, team_id: teamId, date_from: dateFrom, date_to: dateTo, page: 1, page_size: 100 }),
      holidaysApi.list({ site_id: siteId, date_from: dateFrom, date_to: dateTo, page: 1, page_size: 100 }),
    ]);
    if (demandRes.ok) {
      const next: Record<string, string> = {};
      for (const r of demandRes.data.items || []) {
        next[keyOf(r.team_id, r.job_role_id, r.shift_block_id, r.date)] = String(r.required_headcount);
      }
      setEdits(next);
      setDirty({});
    } else {
      if ((demandRes.error as any).status === 403) setForbidden(true);
      else setError(t.loadError);
      setEdits({});
      setDirty({});
    }
    if (holRes.ok) setHolidays(holRes.data.items || []);
    else setHolidays([]);
    setLoading(false);
  }

  useEffect(() => {
    if (siteId !== "" && teamId !== "") {
      if (mode === "hourly") void loadIntervalGrid();
      else void loadGrid();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId, teamId, weekStart, mode, intervalMinutes]);

  function cellValue(team: number, roleId: number, blockId: number, date: string): string {
    return edits[keyOf(team, roleId, blockId, date)] ?? "";
  }

  function setCell(team: number, roleId: number, blockId: number, date: string, value: string) {
    const k = keyOf(team, roleId, blockId, date);
    setEdits((prev) => ({ ...prev, [k]: value }));
    setDirty((prev) => ({ ...prev, [k]: true }));
    setNotice(null);
  }

  function validateValue(v: string): number | null {
    if (v === "") return 0;
    const n = Number(v);
    if (!Number.isInteger(n) || n < 0 || n > 1000) return null;
    return n;
  }

  const intervalStarts = useMemo(() => dayIntervalStarts(intervalMinutes), [intervalMinutes]);

  async function loadIntervalGrid() {
    if (siteId === "" || teamId === "") return;
    setLoading(true);
    setError(null);
    setForbidden(false);
    setNotice(null);
    const dateFrom = days[0];
    const dateTo = days[6];
    const [demandRes, holRes] = await Promise.all([
      demandApi.listIntervals({
        site_id: siteId,
        team_id: teamId,
        date_from: dateFrom,
        date_to: dateTo,
        page: 1,
        page_size: 100,
      }),
      holidaysApi.list({ site_id: siteId, date_from: dateFrom, date_to: dateTo, page: 1, page_size: 100 }),
    ]);
    if (demandRes.ok) {
      const next: Record<string, string> = {};
      for (const r of demandRes.data.items || []) {
        next[intervalKeyOf(r.team_id, r.job_role_id, r.shift_block_id, r.date, r.interval_start_minutes)] =
          String(r.required_headcount);
      }
      setIntervalEdits(next);
      setIntervalDirty({});
    } else {
      if ((demandRes.error as any).status === 403) setForbidden(true);
      else setError(t.loadError);
      setIntervalEdits({});
      setIntervalDirty({});
    }
    if (holRes.ok) setHolidays(holRes.data.items || []);
    else setHolidays([]);
    setLoading(false);
  }

  function intervalCellValue(team: number, roleId: number, blockId: number, date: string, startMin: number): string {
    return intervalEdits[intervalKeyOf(team, roleId, blockId, date, startMin)] ?? "";
  }

  function setIntervalCell(team: number, roleId: number, blockId: number, date: string, startMin: number, value: string) {
    const k = intervalKeyOf(team, roleId, blockId, date, startMin);
    setIntervalEdits((prev) => ({ ...prev, [k]: value }));
    setIntervalDirty((prev) => ({ ...prev, [k]: true }));
    setNotice(null);
  }

  async function saveIntervalChanges() {
    if (siteId === "" || teamId === "") return;
    const dirtyKeys = Object.keys(intervalDirty).filter((k) => intervalDirty[k]);
    if (dirtyKeys.length === 0) return;
    const items: Array<{
      team_id: number;
      job_role_id: number;
      shift_block_id: number;
      date: string;
      interval_start_minutes: number;
      required_headcount: number;
    }> = [];
    for (const k of dirtyKeys) {
      const [teamS, roleS, blockS, date, minS] = k.split("|");
      const v = validateValue(intervalEdits[k] ?? "");
      if (v === null) {
        setError(t.invalidHeadcount);
        return;
      }
      items.push({
        team_id: Number(teamS),
        job_role_id: Number(roleS),
        shift_block_id: Number(blockS),
        date,
        interval_start_minutes: Number(minS),
        required_headcount: v,
      });
    }
    setSaving(true);
    setError(null);
    const res = await demandApi.bulkUpsertIntervals({ site_id: Number(siteId), items });
    if (res.ok) {
      setNotice(t.saved);
      setIntervalDirty({});
      await loadIntervalGrid();
    } else {
      if ((res.error as any).status === 403) setForbidden(true);
      else setError(t.saveError);
    }
    setSaving(false);
  }

  async function doGenerateHourly(dryRun: boolean) {
    if (siteId === "" || teamId === "") return;
    setGenerating(true);
    setError(null);
    const res = await demandApi.generateIntervals({
      site_id: Number(siteId),
      team_id: Number(teamId),
      date_from: days[0],
      date_to: days[6],
      interval_minutes: intervalMinutes,
      source: "daily",
      dry_run: dryRun,
    });
    if (res.ok) {
      const d = res.data;
      const prefix = dryRun ? t.previewGenerate : t.generateHourly;
      setNotice(
        `${prefix}: ${d.created} created, ${d.updated} updated, ${d.skipped} skipped (${d.generated_rows} rows from ${d.source_rows} daily rows).`,
      );
      if (!dryRun) await loadIntervalGrid();
    } else {
      if ((res.error as any).status === 403) setForbidden(true);
      else setError(t.saveError);
    }
    setGenerating(false);
  }

  async function saveChanges() {
    if (siteId === "" || teamId === "") return;
    const dirtyKeys = Object.keys(dirty).filter((k) => dirty[k]);
    if (dirtyKeys.length === 0) return;
    const items: Array<{ team_id: number; job_role_id: number; shift_block_id: number; date: string; required_headcount: number }> = [];
    for (const k of dirtyKeys) {
      const [teamS, roleS, blockS, date] = k.split("|");
      const v = validateValue(edits[k] ?? "");
      if (v === null) {
        setError(t.invalidHeadcount);
        return;
      }
      items.push({
        team_id: Number(teamS),
        job_role_id: Number(roleS),
        shift_block_id: Number(blockS),
        date,
        required_headcount: v,
      });
    }
    setSaving(true);
    setError(null);
    const res = await demandApi.bulkUpsert({ site_id: Number(siteId), items });
    if (res.ok) {
      setNotice(t.saved);
      setDirty({});
      await loadGrid();
    } else {
      if ((res.error as any).status === 403) setForbidden(true);
      else setError(t.saveError);
    }
    setSaving(false);
  }

  function applyFill() {
    if (teamId === "") return;
    const v = validateValue(fillValue);
    if (v === null) {
      setError(t.invalidHeadcount);
      return;
    }
    const next = { ...edits };
    const nextDirty = { ...dirty };
    for (const combo of rowCombos) {
      for (const day of days) {
        const k = keyOf(Number(teamId), combo.role.id, combo.block.id, day);
        next[k] = String(v);
        nextDirty[k] = true;
      }
    }
    setEdits(next);
    setDirty(nextDirty);
    setNotice(null);
  }

  function clearVisible() {
    setFillValue("0");
    if (teamId === "") return;
    const next = { ...edits };
    const nextDirty = { ...dirty };
    for (const combo of rowCombos) {
      for (const day of days) {
        const k = keyOf(Number(teamId), combo.role.id, combo.block.id, day);
        next[k] = "0";
        nextDirty[k] = true;
      }
    }
    setEdits(next);
    setDirty(nextDirty);
    setNotice(null);
  }

  async function doCopyWeek() {
    if (siteId === "" || teamId === "" || !targetWeek) return;
    setCopying(true);
    setError(null);
    const res = await demandApi.copyWeek({
      site_id: Number(siteId),
      team_id: Number(teamId),
      source_week_start: weekStart,
      target_week_start: targetWeek,
    });
    if (res.ok) {
      setNotice(t.copySuccess);
      if (targetWeek === weekStart) await loadGrid();
    } else {
      if ((res.error as any).status === 403) setForbidden(true);
      else setError(t.copyError);
    }
    setCopying(false);
  }

  const dirtyCount = Object.values(dirty).filter(Boolean).length;

  if (forbidden) {
    return (
      <div className="ls-page-stack">
        <PageHeader title={t.title} description={t.intro} actions={<Link className="ls-button ls-button--secondary" to="/settings#settings-demand-defaults">{strings.settingsPage.configure}</Link>} />
        <Alert kind="error">{t.forbidden}</Alert>
      </div>
    );
  }

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={t.title}
        description={t.intro}
        actions={<div className="ls-flex-row ls-gap-2"><Link className="ls-button ls-button--secondary" to="/settings#settings-demand-defaults">{strings.settingsPage.configure}</Link><ImportLink type="demand_history" /></div>}
      />

      {error ? <Alert kind="error">{error}</Alert> : null}
      {notice ? <Alert kind="success">{notice}</Alert> : null}
      {!canEdit ? <Alert kind="info">{t.readOnly}</Alert> : null}

      <div className="ls-panel ls-filter-bar">
        <label className="ls-field">
          <span className="ls-label">{t.site}</span>
          <select
            className="ls-select"
            value={siteId}
            onChange={(e) => setSiteId(e.target.value ? Number(e.target.value) : "")}
          >
            <option value="">{strings.holidays.selectSite}</option>
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.code})
              </option>
            ))}
          </select>
        </label>
        <label className="ls-field">
          <span className="ls-label">{t.team}</span>
          <select
            className="ls-select"
            value={teamId}
            onChange={(e) => setTeamId(e.target.value ? Number(e.target.value) : "")}
            disabled={siteId === ""}
          >
            <option value="">{t.team}</option>
            {teams.map((tm) => (
              <option key={tm.id} value={tm.id}>
                {tm.name} ({tm.code})
              </option>
            ))}
          </select>
        </label>
        <label className="ls-field">
          <span className="ls-label">{t.week}</span>
          <input
            className="ls-input"
            type="date"
            value={weekStart}
            onChange={(e) => {
              const v = e.target.value;
              if (!v) return;
              const d = new Date(v + "T00:00:00Z");
              setWeekStart(fmtDate(isoWeekStart(new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))));
            }}
          />
        </label>
        <Button
          variant="secondary"
          onClick={() => void (mode === "hourly" ? loadIntervalGrid() : loadGrid())}
          disabled={siteId === "" || teamId === "" || loading}
        >
          {t.load}
        </Button>
        <label className="ls-field">
          <span className="ls-label">{t.view}</span>
          <select className="ls-select" value={mode} onChange={(e) => setMode(e.target.value as "daily" | "hourly")}>
            <option value="daily">{t.daily}</option>
            <option value="hourly">{t.hourly}</option>
          </select>
        </label>
        {mode === "hourly" ? (
          <label className="ls-field">
            <span className="ls-label">{t.interval}</span>
            <select className="ls-select" value={intervalMinutes} onChange={(e) => setIntervalMinutes(Number(e.target.value) as 30 | 60)}>
              <option value={60}>{t.interval60}</option>
              <option value={30}>{t.interval30}</option>
            </select>
          </label>
        ) : null}
      </div>

      {mode === "hourly" ? (
        <div className="ls-panel ls-flex-row ls-flex-row--end">
          <Button variant="secondary" onClick={() => void doGenerateHourly(true)} disabled={!canEdit || siteId === "" || teamId === "" || generating}>
            {generating ? t.working : t.previewGenerate}
          </Button>
          <Button onClick={() => void doGenerateHourly(false)} disabled={!canEdit || siteId === "" || teamId === "" || generating}>
            {generating ? t.working : t.generateHourly}
          </Button>
          <Button variant="secondary" onClick={() => void saveIntervalChanges()} disabled={!canEdit || saving || Object.values(intervalDirty).filter(Boolean).length === 0}>
            {saving ? t.working : t.saveIntervals}
          </Button>
        </div>
      ) : null}

      <DemandTemplatesPanel
        siteId={siteId}
        teamId={teamId}
        canEdit={canEdit}
        onApplied={() => {
          void loadGrid();
          void loadIntervalGrid();
        }}
      />

      <div className="ls-panel ls-flex-row ls-flex-row--end">
        <label className="ls-field">
          <span className="ls-label">{t.fillValue}</span>
          <input
            className="ls-input ls-w-6rem"
            type="number"
            min={0}
            max={1000}
            value={fillValue}
            onChange={(e) => setFillValue(e.target.value)}
          />
        </label>
        <Button
          variant="secondary"
          onClick={applyFill}
          disabled={!canEdit || teamId === "" || rowCombos.length === 0}
        >
          {t.bulkFill}
        </Button>
        <Button
          variant="secondary"
          onClick={clearVisible}
          disabled={!canEdit || teamId === "" || rowCombos.length === 0}
        >
          {t.clear}
        </Button>
        <label className="ls-field">
          <span className="ls-label">{t.targetWeek}</span>
          <input
            className="ls-input"
            type="date"
            value={targetWeek}
            onChange={(e) => {
              const v = e.target.value;
              if (!v) {
                setTargetWeek("");
                return;
              }
              const d = new Date(v + "T00:00:00Z");
              setTargetWeek(
                fmtDate(isoWeekStart(new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))),
              );
            }}
          />
        </label>
        <Button
          variant="secondary"
          onClick={() => void doCopyWeek()}
          disabled={!canEdit || !targetWeek || siteId === "" || teamId === "" || copying}
        >
          {copying ? strings.common.loading : t.copyWeek}
        </Button>
        <div className="ls-ml-auto ls-flex-row">
          {dirtyCount > 0 ? (
            <span role="status" aria-live="polite">
              <strong>{t.unsaved}</strong> ({dirtyCount})
            </span>
          ) : null}
          <Button onClick={() => void saveChanges()} disabled={!canEdit || saving || dirtyCount === 0}>
            {saving ? strings.common.loading : t.saveChanges}
          </Button>
        </div>
      </div>

      {loading || loadingRefs ? (
        <LoadingState label={t.loading} />
      ) : siteId === "" || teamId === "" ? (
        <p className="ls-muted">{t.noContext}</p>
      ) : rowCombos.length === 0 ? (
        <p className="ls-muted">{t.empty}</p>
      ) : mode === "daily" ? (
        <div className="ls-table-wrap">
          <table className="ls-table ls-demand-table">
            <thead>
              <tr>
                <th>{t.role}</th>
                <th>{t.block}</th>
                {days.map((day) => {
                  const hols = holidayByDate.get(day) || [];
                  const isHol = hols.length > 0;
                  return (
                    <th
                      key={day}
                      className={isHol ? "ls-demand-head--holiday" : undefined}
                      title={hols.map((h) => h.name).join(", ")}
                    >
                      <div>{day}</div>
                      {isHol ? (
                        <div className="ls-demand-holiday-note">
                          {t.holiday}: {hols.map((h) => h.name).join(", ")}
                        </div>
                      ) : null}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rowCombos.map((combo) => (
                <tr key={`${combo.role.id}-${combo.block.id}`}>
                  <td>
                    <strong>{combo.role.name}</strong>
                  </td>
                  <td>{combo.block.name}</td>
                  {days.map((day) => {
                    const k = keyOf(Number(teamId), combo.role.id, combo.block.id, day);
                    const isHol = holidayByDate.has(day);
                    const val = cellValue(Number(teamId), combo.role.id, combo.block.id, day);
                    return (
                      <td
                        key={day}
                        className={`ls-demand-cell${isHol ? " ls-demand-cell--holiday" : ""}`}
                      >
                        <input
                          className="ls-input"
                          aria-label={`${combo.role.name} ${combo.block.name} ${day}`}
                          type="number"
                          min={0}
                          max={1000}
                          inputMode="numeric"
                          value={val}
                          disabled={!canEdit}
                          onChange={(e) =>
                            setCell(Number(teamId), combo.role.id, combo.block.id, day, e.target.value)
                          }
                        />
                        {dirty[k] ? (
                          <span className="ls-dirty-mark" aria-hidden="true" title={t.unsaved}>
                            {" *"}
                          </span>
                        ) : null}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="ls-table-wrap">
          <table className="ls-table ls-demand-table">
            <thead>
              <tr>
                <th>{t.role}</th>
                <th>{t.block}</th>
                <th>{t.interval}</th>
                {days.map((day) => {
                  const hols = holidayByDate.get(day) || [];
                  const isHol = hols.length > 0;
                  return (
                    <th key={day} className={isHol ? "ls-demand-head--holiday" : undefined} title={hols.map((h) => h.name).join(", ")}>
                      <div>{day}</div>
                      {isHol ? <div className="ls-demand-holiday-note">{t.holiday}: {hols.map((h) => h.name).join(", ")}</div> : null}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rowCombos.flatMap((combo) =>
                intervalStarts.map((startMin) => (
                  <tr key={`${combo.role.id}-${combo.block.id}-${startMin}`}>
                    <td><strong>{combo.role.name}</strong></td>
                    <td>{combo.block.name}</td>
                    <td>{fmtInterval(startMin)}</td>
                    {days.map((day) => {
                      const k = intervalKeyOf(Number(teamId), combo.role.id, combo.block.id, day, startMin);
                      const isHol = holidayByDate.has(day);
                      const val = intervalCellValue(Number(teamId), combo.role.id, combo.block.id, day, startMin);
                      return (
                        <td key={day} className={`ls-demand-cell${isHol ? " ls-demand-cell--holiday" : ""}`}>
                          <input
                            className="ls-input"
                            aria-label={`${combo.role.name} ${combo.block.name} ${day} ${fmtInterval(startMin)}`}
                            type="number"
                            min={0}
                            max={1000}
                            inputMode="numeric"
                            value={val}
                            disabled={!canEdit}
                            onChange={(e) =>
                              setIntervalCell(Number(teamId), combo.role.id, combo.block.id, day, startMin, e.target.value)
                            }
                          />
                          {intervalDirty[k] ? <span className="ls-dirty-mark" aria-hidden="true" title={t.unsaved}> *</span> : null}
                        </td>
                      );
                    })}
                  </tr>
                )),
              )}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
