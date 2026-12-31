// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useMemo, useState } from "react";

import { asRoleCode } from "../api";
import { demandApi } from "../api/demand";
import { holidaysApi, type HolidayRow } from "../api/holidays";
import { orgApi } from "../api/org";
import { useAuth } from "../auth/AuthProvider";
import { strings } from "../i18n/strings";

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
    if (siteId !== "" && teamId !== "") void loadGrid();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId, teamId, weekStart]);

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
      <div className="page">
        <h1>{t.title}</h1>
        <p role="alert">{t.forbidden}</p>
      </div>
    );
  }

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>{t.title}</h1>
          <p className="muted">{t.intro}</p>
        </div>
      </div>

      {error && <p role="alert" className="error-text">{error}</p>}
      {notice && <p role="status" className="notice-text">{notice}</p>}
      {!canEdit && <p className="muted">{t.readOnly}</p>}

      <div className="filters" style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "end" }}>
        <label>
          {t.site}
          <select value={siteId} onChange={(e) => setSiteId(e.target.value ? Number(e.target.value) : "")}>
            <option value="">{strings.holidays.selectSite}</option>
            {sites.map((s) => (
              <option key={s.id} value={s.id}>{s.name} ({s.code})</option>
            ))}
          </select>
        </label>
        <label>
          {t.team}
          <select value={teamId} onChange={(e) => setTeamId(e.target.value ? Number(e.target.value) : "")} disabled={siteId === ""}>
            <option value="">{t.team}</option>
            {teams.map((tm) => (
              <option key={tm.id} value={tm.id}>{tm.name} ({tm.code})</option>
            ))}
          </select>
        </label>
        <label>
          {t.week}
          <input type="date" value={weekStart} onChange={(e) => {
            const v = e.target.value;
            if (!v) return;
            const d = new Date(v + "T00:00:00Z");
            setWeekStart(fmtDate(isoWeekStart(new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))));
          }} />
        </label>
        <button type="button" className="btn-secondary" onClick={() => void loadGrid()} disabled={siteId === "" || teamId === "" || loading}>
          {t.load}
        </button>
      </div>

      <div style={{ display: "flex", gap: "0.75rem", flexWrap: "wrap", alignItems: "end", margin: "1rem 0" }}>
        <label>
          {t.fillValue}
          <input type="number" min={0} max={1000} value={fillValue} onChange={(e) => setFillValue(e.target.value)} style={{ width: "6rem" }} />
        </label>
        <button type="button" className="btn-secondary" onClick={applyFill} disabled={!canEdit || teamId === "" || rowCombos.length === 0}>
          {t.bulkFill}
        </button>
        <button type="button" className="btn-secondary" onClick={clearVisible} disabled={!canEdit || teamId === "" || rowCombos.length === 0}>
          {t.clear}
        </button>
        <label>
          {t.targetWeek}
          <input type="date" value={targetWeek} onChange={(e) => {
            const v = e.target.value;
            if (!v) { setTargetWeek(""); return; }
            const d = new Date(v + "T00:00:00Z");
            setTargetWeek(fmtDate(isoWeekStart(new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))));
          }} />
        </label>
        <button type="button" className="btn-secondary" onClick={() => void doCopyWeek()} disabled={!canEdit || !targetWeek || siteId === "" || teamId === "" || copying}>
          {copying ? "..." : t.copyWeek}
        </button>
        <div style={{ marginLeft: "auto", display: "flex", gap: "0.75rem", alignItems: "center" }}>
          {dirtyCount > 0 && <span role="status" aria-live="polite"><strong>{t.unsaved}</strong> ({dirtyCount})</span>}
          <button type="button" className="btn-primary" onClick={() => void saveChanges()} disabled={!canEdit || saving || dirtyCount === 0}>
            {saving ? "..." : t.saveChanges}
          </button>
        </div>
      </div>

      {loading || loadingRefs ? (
        <p>{t.loading}</p>
      ) : siteId === "" || teamId === "" ? (
        <p className="muted">{t.noContext}</p>
      ) : rowCombos.length === 0 ? (
        <p className="muted">{t.empty}</p>
      ) : (
        <div style={{ overflowX: "auto" }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>{t.role}</th>
                <th>{t.block}</th>
                {days.map((day) => {
                  const hols = holidayByDate.get(day) || [];
                  const isHol = hols.length > 0;
                  return (
                    <th key={day} style={isHol ? { background: "#fff7d6" } : undefined} title={hols.map((h) => h.name).join(", ")}>
                      <div>{day}</div>
                      {isHol && <div style={{ fontSize: "0.75rem" }}>{t.holiday}: {hols.map((h) => h.name).join(", ")}</div>}
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rowCombos.map((combo) => (
                <tr key={`${combo.role.id}-${combo.block.id}`}>
                  <td>{combo.role.name}</td>
                  <td>{combo.block.name}</td>
                  {days.map((day) => {
                    const k = keyOf(Number(teamId), combo.role.id, combo.block.id, day);
                    const isHol = holidayByDate.has(day);
                    const val = cellValue(Number(teamId), combo.role.id, combo.block.id, day);
                    return (
                      <td key={day} style={isHol ? { background: "#fffbe6" } : undefined}>
                        <input
                          aria-label={`${combo.role.name} ${combo.block.name} ${day}`}
                          type="number"
                          min={0}
                          max={1000}
                          inputMode="numeric"
                          value={val}
                          disabled={!canEdit}
                          onChange={(e) => setCell(Number(teamId), combo.role.id, combo.block.id, day, e.target.value)}
                          style={{ width: "5rem" }}
                        />
                        {dirty[k] ? <span aria-hidden="true" title={t.unsaved}> *</span> : null}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
