// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";

import { schedulesApi, type Schedule, type ScheduleAssignment } from "../api/schedules";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

export function ScheduleDetailPage() {
  const { scheduleId } = useParams();
  const id = Number(scheduleId);
  const navigate = useNavigate();
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [assignments, setAssignments] = useState<ScheduleAssignment[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [employeeId, setEmployeeId] = useState("");
  const [shiftTemplateId, setShiftTemplateId] = useState("");
  const [date, setDate] = useState("");

  async function load() {
    if (!id) return;
    const [s, a] = await Promise.all([schedulesApi.get(id), schedulesApi.listAssignments(id)]);
    if (s.ok) setSchedule(s.data); else setError(s.error.detail ?? "Failed to load schedule");
    if (a.ok) setAssignments(a.data.items); else setError(a.error.detail ?? "Failed to load assignments");
  }

  useEffect(() => { void load(); }, [id]);

  async function publish() {
    setError(null);
    const res = await schedulesApi.publish(id);
    if (res.ok) setSchedule(res.data); else setError(res.error.detail ?? "Publish failed");
    await load();
  }

  async function newVersion() {
    setError(null);
    const res = await schedulesApi.newVersion(id);
    if (res.ok) navigate(`/schedules/${res.data.id}`);
    else setError(res.error.detail ?? "New version failed");
  }

  async function addAssignment(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const res = await schedulesApi.addAssignment(id, {
      employee_id: employeeId.trim() === "" ? null : Number(employeeId),
      shift_template_id: Number(shiftTemplateId),
      date,
      source: "manual",
    });
    if (res.ok) {
      setEmployeeId(""); setShiftTemplateId(""); setDate("");
      await load();
    } else setError(res.error.detail ?? "Failed to add assignment");
  }

  async function removeAssignment(assignmentId: number) {
    setError(null);
    const res = await schedulesApi.removeAssignment(id, assignmentId);
    if (res.ok) await load(); else setError(res.error.detail ?? "Failed to remove");
  }

  const isDraft = schedule?.status === "draft";
  return (
    <div>
      <PageHeader title={`${strings.schedules.detail} #${id}`} description={schedule ? `Site ${schedule.site_id} · ${schedule.week_start} · v${schedule.version} · ${schedule.status}` : ""} />
      {error && <div className="ls-alert ls-alert--error" role="alert">{error}</div>}

      {schedule && (
        <section className="ls-panel ls-mb-6">
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {isDraft && <button className="ls-button ls-button--primary" onClick={() => void publish()}>{strings.schedules.publish}</button>}
            {schedule.status === "published" && <button className="ls-button" onClick={() => void newVersion()}>{strings.schedules.newVersion}</button>}
            {schedule.status === "published" && <span className="ls-muted">{strings.schedules.publishedReadonly}</span>}
          </div>
        </section>
      )}

      <section className="ls-panel ls-mb-6">
        <h3 className="ls-panel__title">{strings.schedules.assignments}</h3>
        {isDraft && (
          <form onSubmit={addAssignment} style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "end", marginBottom: 12 }}>
            <label>{strings.schedules.employeeId}<input className="ls-input" value={employeeId} onChange={(e) => setEmployeeId(e.target.value)} placeholder={strings.schedules.openShiftPlaceholder} /></label>
            <label>{strings.schedules.shiftTemplateId}<input className="ls-input" value={shiftTemplateId} onChange={(e) => setShiftTemplateId(e.target.value)} required /></label>
            <label>{strings.schedules.date}<input className="ls-input" type="date" value={date} onChange={(e) => setDate(e.target.value)} required /></label>
            <button className="ls-button ls-button--primary" type="submit">{strings.schedules.addAssignment}</button>
          </form>
        )}
        <table className="ls-table">
          <thead><tr><th>{strings.schedules.colId}</th><th>{strings.schedules.date}</th><th>{strings.schedules.colEmployee}</th><th>{strings.schedules.colShiftTemplate}</th><th>{strings.schedules.colSource}</th><th>{strings.schedules.colLocked}</th><th></th></tr></thead>
          <tbody>
            {assignments.map((a) => (
              <tr key={a.id}>
                <td>{a.id}</td><td>{a.date}</td><td>{a.employee_id ?? "Open shift"}</td><td>{a.shift_template_id}</td><td>{a.source}</td><td>{a.locked ? "yes" : "no"}</td>
                <td>{isDraft && <button className="ls-button ls-button--sm" onClick={() => void removeAssignment(a.id)}>{strings.schedules.remove}</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
