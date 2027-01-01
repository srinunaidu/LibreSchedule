// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { orgApi, type OrgRow } from "../../api/org";
import { workforceApi, type Row } from "../../api/workforce";
import { unwrap } from "../../api/problems";
import { Alert } from "../../components/Alert";
import { PageHeader } from "../../components/PageHeader";
import { strings } from "../../i18n/strings";
import { useAuth } from "../../auth/AuthProvider";
import { AvailabilityPanel } from "../availability/AvailabilityPanel";

type Tab = "overview" | "skills" | "patterns" | "availability" | "timeoff";

export function AssociateDetailPage() {
  const { employeeId } = useParams();
  const id = Number(employeeId);
  const qc = useQueryClient();
  const { user } = useAuth();
  const role = user?.role_code;
  const canCreateDeleteAvailability = role === "admin";
  const canEditAvailability = role === "admin" || role === "analyst";
  const [tab, setTab] = useState<Tab>("overview");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [skillId, setSkillId] = useState("");
  const [level, setLevel] = useState("");
  const [patternId, setPatternId] = useState("");
  const [effectiveFrom, setEffectiveFrom] = useState("");
  const [effectiveTo, setEffectiveTo] = useState("");

  const emp = useQuery({ queryKey: ["workforce", "employee", id], queryFn: () => workforceApi.getEmployee(id).then(unwrap), enabled: Number.isFinite(id) });
  const skills = useQuery({ queryKey: ["workforce", "employee", id, "skills"], queryFn: () => workforceApi.listSkills(id).then(unwrap), enabled: Number.isFinite(id) });
  const assignments = useQuery({ queryKey: ["workforce", "employee", id, "assignments"], queryFn: () => workforceApi.listAssignments(id).then(unwrap), enabled: Number.isFinite(id) });
  const allSkills = useQuery({ queryKey: ["org", "skills", "all"], queryFn: () => orgApi.list("skills", { page: 1, page_size: 200 }).then(unwrap) });
  const patterns = useQuery({ queryKey: ["org", "shift-patterns", "all"], queryFn: () => orgApi.list("shift-patterns", { page: 1, page_size: 200 }).then(unwrap) });

  const employee = emp.data as Row | undefined;
  const archived = Boolean(employee?.archived_at);

  async function addSkill(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null); setErr(null);
    const res = await workforceApi.upsertSkill(id, Number(skillId), { level: level === "" ? null : Number(level) });
    if (res.ok) { setMsg(strings.workforce.saved); setSkillId(""); setLevel(""); await qc.invalidateQueries({ queryKey: ["workforce", "employee", id] }); }
    else setErr(res.error.detail);
  }

  async function removeSkill(sid: number) {
    setMsg(null); setErr(null);
    const res = await workforceApi.deleteSkill(id, sid);
    if (res.ok) { setMsg(strings.workforce.saved); await qc.invalidateQueries({ queryKey: ["workforce", "employee", id] }); }
    else setErr(res.error.detail);
  }

  async function addAssignment(e: React.FormEvent) {
    e.preventDefault();
    setMsg(null); setErr(null);
    const res = await workforceApi.createAssignment({
      employee_id: id,
      pattern_id: Number(patternId),
      effective_from: effectiveFrom,
      effective_to: effectiveTo || null,
    });
    if (res.ok) { setMsg(strings.workforce.saved); setPatternId(""); setEffectiveFrom(""); setEffectiveTo(""); await qc.invalidateQueries({ queryKey: ["workforce", "employee", id, "assignments"] }); }
    else setErr(res.error.detail);
  }

  async function endAssignment(a: Row) {
    setMsg(null); setErr(null);
    const today = new Date().toISOString().slice(0, 10);
    const res = await workforceApi.updateAssignment(a.id, { effective_to: today });
    if (res.ok) { setMsg(strings.workforce.saved); await qc.invalidateQueries({ queryKey: ["workforce", "employee", id, "assignments"] }); }
    else setErr(res.error.detail);
  }

  if (emp.isPending) return <p>{strings.common.loading}</p>;
  if (emp.isError || !employee) return <p>{strings.workforce.loadError}</p>;

  const skillItems = (skills.data ?? []) as Row[];
  const assignmentItems = (assignments.data ?? []) as Row[];
  const allSkillItems = (allSkills.data?.items ?? []) as OrgRow[];
  const patternItems = (patterns.data?.items ?? []) as OrgRow[];
  const skillName = (sid: number) => allSkillItems.find((s) => s.id === sid)?.name ?? String(sid);
  const patternName = (pid: number) => patternItems.find((p) => p.id === pid)?.name ?? String(pid);

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={`${employee.first_name} ${employee.last_name} (${employee.employee_number})`}
      />
      {archived ? <Alert kind="info">{strings.workforce.archived}</Alert> : null}
      {msg ? <Alert kind="info">{msg}</Alert> : null}
      {err ? <Alert kind="error">{err}</Alert> : null}

      <div className="ls-tabs" role="tablist" aria-label={strings.workforce.title}>
        {([
          ["overview", strings.workforce.overview],
          ["skills", strings.workforce.skills],
          ["patterns", strings.workforce.patternAssignments],
          ["availability", strings.workforce.availability],
          ["timeoff", strings.workforce.timeOff],
        ] as [Tab, string][]).map(([k, label]) => (
          <button
            key={k}
            className={tab === k ? "ls-tabs__tab ls-tabs__tab--active" : "ls-tabs__tab"}
            role="tab"
            aria-selected={tab === k}
            aria-controls={`tab-${k}`}
            id={`tabbtn-${k}`}
            type="button"
            onClick={() => setTab(k)}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === "overview" ? (
        <section role="tabpanel" id="tab-overview" aria-labelledby="tabbtn-overview" className="ls-panel">
          <dl className="ls-detail-grid">
            <div><dt>{strings.workforce.employeeNumber}</dt><dd>{employee.employee_number}</dd></div>
            <div><dt>{strings.workforce.email}</dt><dd>{employee.email ?? ""}</dd></div>
            <div><dt>{strings.workforce.site}</dt><dd>{String(employee.site_id)}</dd></div>
            <div><dt>{strings.workforce.team}</dt><dd>{employee.team_id == null ? "" : String(employee.team_id)}</dd></div>
            <div><dt>{strings.workforce.jobRole}</dt><dd>{String(employee.job_role_id)}</dd></div>
            <div><dt>{strings.workforce.status}</dt><dd>{employee.employment_status}</dd></div>
            <div><dt>{strings.workforce.contractedHours}</dt><dd>{String(employee.contracted_hours_per_week)}</dd></div>
            <div><dt>{strings.workforce.maxHours}</dt><dd>{String(employee.max_hours_per_week)}</dd></div>
            <div><dt>{strings.workforce.seniorityDate}</dt><dd>{employee.seniority_date ?? ""}</dd></div>
          </dl>
        </section>
      ) : null}

      {tab === "skills" ? (
        <section role="tabpanel" id="tab-skills" aria-labelledby="tabbtn-skills" className="ls-panel ls-page-stack">
          <h3>{strings.workforce.skills}</h3>
          {!archived ? (
            <form className="ls-form-grid" onSubmit={addSkill} aria-label={strings.workforce.addSkill}>
              <label>{strings.workforce.skills}
                <select value={skillId} onChange={(e) => setSkillId(e.target.value)} required>
                  <option value="">—</option>
                  {allSkillItems.map((s) => <option key={s.id} value={s.id}>{s.name} ({s.code})</option>)}
                </select>
              </label>
              <label>{strings.workforce.level}<input type="number" min={0} value={level} onChange={(e) => setLevel(e.target.value)} /></label>
              <button type="submit">{strings.workforce.addSkill}</button>
            </form>
          ) : null}
          {skillItems.length === 0 ? <p>{strings.workforce.noSkills}</p> : (
            <div className="ls-table-wrap"><table className="ls-table">
              <thead><tr><th>{strings.workforce.skills}</th><th>{strings.workforce.level}</th><th>{strings.common.actions}</th></tr></thead>
              <tbody>
                {skillItems.map((s) => (
                  <tr key={s.skill_id}>
                    <td>{skillName(s.skill_id)}</td>
                    <td>{s.level ?? ""}</td>
                    <td>{!archived ? <button type="button" onClick={() => void removeSkill(s.skill_id)}>{strings.workforce.removeSkill}</button> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
        </section>
      ) : null}

      {tab === "patterns" ? (
        <section role="tabpanel" id="tab-patterns" aria-labelledby="tabbtn-patterns" className="ls-panel ls-page-stack">
          <h3>{strings.workforce.patternAssignments}</h3>
          {!archived ? (
            <form className="ls-form-grid" onSubmit={addAssignment} aria-label={strings.workforce.assignPattern}>
              <label>{strings.workforce.pattern}
                <select value={patternId} onChange={(e) => setPatternId(e.target.value)} required>
                  <option value="">—</option>
                  {patternItems.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.code})</option>)}
                </select>
              </label>
              <label>{strings.workforce.effectiveFrom}<input type="date" value={effectiveFrom} onChange={(e) => setEffectiveFrom(e.target.value)} required /></label>
              <label>{strings.workforce.effectiveTo}<input type="date" value={effectiveTo} onChange={(e) => setEffectiveTo(e.target.value)} /></label>
              <button type="submit">{strings.workforce.assignPattern}</button>
            </form>
          ) : null}
          {assignmentItems.length === 0 ? <p>{strings.workforce.noAssignments}</p> : (
            <div className="ls-table-wrap"><table className="ls-table">
              <thead><tr><th>{strings.workforce.pattern}</th><th>{strings.workforce.effectiveFrom}</th><th>{strings.workforce.effectiveTo}</th><th>{strings.common.actions}</th></tr></thead>
              <tbody>
                {assignmentItems.map((a) => (
                  <tr key={a.id}>
                    <td>{patternName(a.pattern_id)}</td>
                    <td>{a.effective_from}</td>
                    <td>{a.effective_to ?? ""}</td>
                    <td>{!archived && !a.effective_to ? <button type="button" onClick={() => void endAssignment(a)}>{strings.workforce.endDate}</button> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>
          )}
        </section>
      ) : null}

      {tab === "availability" ? (
        <section role="tabpanel" id="tab-availability" aria-labelledby="tabbtn-availability" className="ls-panel ls-page-stack">
          <h3>{strings.workforce.availability}</h3>
          <AvailabilityPanel mode={{ kind: "onbehalf", employeeId: id, canCreateDelete: canCreateDeleteAvailability, canEdit: canEditAvailability }} />
        </section>
      ) : null}

      {tab === "timeoff" ? (
        <section role="tabpanel" id="tab-timeoff" aria-labelledby="tabbtn-timeoff" className="ls-panel ls-page-stack">
          <h3>{strings.workforce.timeOff}</h3>
          <p>{strings.workforce.timeOffPlaceholder}</p>
        </section>
      ) : null}
    </div>
  );
}
