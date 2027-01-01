// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router";

import { schedulesApi, type Schedule, type ScheduleAssignment } from "../api/schedules";
import { Alert } from "../components/Alert";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Badge, Button } from "../components/ui";
import { strings, t } from "../i18n/strings";

export function ScheduleDetailPage() {
  const { scheduleId } = useParams();
  const id = Number(scheduleId);
  const navigate = useNavigate();
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [assignments, setAssignments] = useState<ScheduleAssignment[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [employeeId, setEmployeeId] = useState("");
  const [shiftTemplateId, setShiftTemplateId] = useState("");
  const [date, setDate] = useState("");

  const load = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    const [s, a] = await Promise.all([schedulesApi.get(id), schedulesApi.listAssignments(id)]);
    if (s.ok) setSchedule(s.data);
    else setError(s.error.detail ?? strings.schedules.loadError);
    if (a.ok) setAssignments(a.data.items);
    else setError(a.error.detail ?? strings.schedules.loadError);
    setLoading(false);
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  async function publish() {
    setError(null);
    const res = await schedulesApi.publish(id);
    if (res.ok) setSchedule(res.data);
    else setError(res.error.detail ?? strings.schedules.publishError);
    await load();
  }

  async function newVersion() {
    setError(null);
    const res = await schedulesApi.newVersion(id);
    if (res.ok) navigate(`/schedules/${res.data.id}`);
    else setError(res.error.detail ?? strings.schedules.newVersionError);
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
      setEmployeeId("");
      setShiftTemplateId("");
      setDate("");
      await load();
    } else {
      setError(res.error.detail ?? strings.schedules.addAssignmentError);
    }
  }

  async function removeAssignment(assignmentId: number) {
    setError(null);
    const res = await schedulesApi.removeAssignment(id, assignmentId);
    if (res.ok) await load();
    else setError(res.error.detail ?? strings.schedules.removeAssignmentError);
  }

  const isDraft = schedule?.status === "draft";
  const description = schedule
    ? t(strings.schedules.detailSummary, {
        site: schedule.site_id,
        week: schedule.week_start,
        version: schedule.version,
        status: schedule.status,
      })
    : "";

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={t(strings.schedules.detailTitle, { id })}
        description={description}
      />

      {error ? <Alert kind="error">{error}</Alert> : null}

      {loading && !schedule ? (
        <LoadingState label={strings.schedules.loading} />
      ) : (
        <>
          {schedule ? (
            <section className="ls-panel">
              <div className="ls-panel__header">
                <h3 className="ls-panel__title">{strings.schedules.detail}</h3>
                <Badge
                  tone={
                    schedule.status === "published"
                      ? "success"
                      : schedule.status === "archived"
                        ? "neutral"
                        : "warning"
                  }
                >
                  {schedule.status}
                </Badge>
              </div>
              <div className="ls-flex-row">
                {isDraft ? (
                  <Button onClick={() => void publish()}>{strings.schedules.publish}</Button>
                ) : null}
                {schedule.status === "published" ? (
                  <Button variant="secondary" onClick={() => void newVersion()}>
                    {strings.schedules.newVersion}
                  </Button>
                ) : null}
                {schedule.status === "published" ? (
                  <span className="ls-muted">{strings.schedules.publishedReadonly}</span>
                ) : null}
              </div>
            </section>
          ) : null}

          <section className="ls-panel">
            <h3 className="ls-panel__title">{strings.schedules.assignments}</h3>

            {isDraft ? (
              <form onSubmit={addAssignment} className="ls-form ls-form-row ls-mb-4">
                <div className="ls-field ls-field--grow">
                  <label className="ls-label" htmlFor="assignment-employee">
                    {strings.schedules.employeeId}
                  </label>
                  <input
                    id="assignment-employee"
                    className="ls-input"
                    value={employeeId}
                    onChange={(e) => setEmployeeId(e.target.value)}
                    placeholder={strings.schedules.openShiftPlaceholder}
                  />
                </div>
                <div className="ls-field">
                  <label className="ls-label" htmlFor="assignment-template">
                    {strings.schedules.shiftTemplateId}
                  </label>
                  <input
                    id="assignment-template"
                    className="ls-input"
                    inputMode="numeric"
                    value={shiftTemplateId}
                    onChange={(e) => setShiftTemplateId(e.target.value)}
                    required
                  />
                </div>
                <div className="ls-field">
                  <label className="ls-label" htmlFor="assignment-date">
                    {strings.schedules.date}
                  </label>
                  <input
                    id="assignment-date"
                    className="ls-input"
                    type="date"
                    value={date}
                    onChange={(e) => setDate(e.target.value)}
                    required
                  />
                </div>
                <Button type="submit">{strings.schedules.addAssignment}</Button>
              </form>
            ) : null}

            <div className="ls-table-wrap">
              <table className="ls-table">
                <thead>
                  <tr>
                    <th>{strings.schedules.colId}</th>
                    <th>{strings.schedules.date}</th>
                    <th>{strings.schedules.colEmployee}</th>
                    <th>{strings.schedules.colShiftTemplate}</th>
                    <th>{strings.schedules.colSource}</th>
                    <th>{strings.schedules.colLocked}</th>
                    <th>{strings.common.actions}</th>
                  </tr>
                </thead>
                <tbody>
                  {assignments.map((a) => (
                    <tr key={a.id}>
                      <td>{a.id}</td>
                      <td>{a.date}</td>
                      <td>{a.employee_id ?? strings.schedules.openShiftPlaceholder}</td>
                      <td>{a.shift_template_id}</td>
                      <td>{a.source}</td>
                      <td>{a.locked ? strings.schedules.yes : strings.schedules.no}</td>
                      <td>
                        {isDraft ? (
                          <Button
                            variant="danger"
                            size="sm"
                            onClick={() => void removeAssignment(a.id)}
                          >
                            {strings.schedules.remove}
                          </Button>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
