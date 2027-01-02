// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";

import { insightsApi, type MyFairness } from "../api/insights";
import { Alert } from "./Alert";
import { EmptyState } from "./EmptyState";
import { LoadingState } from "./LoadingState";
import { strings } from "../i18n/strings";

function fmt(v: unknown): string {
  if (typeof v === "number" && Number.isFinite(v)) {
    return Number.isInteger(v) ? String(v) : v.toFixed(2);
  }
  return "—";
}

export function FairnessCard() {
  const [data, setData] = useState<MyFairness | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const res = await insightsApi.myFairness();
        if (res.ok) setData(res.data);
        else setError(res.error.detail || strings.profile.fairnessLoadError);
      } catch {
        setError(strings.profile.fairnessLoadError);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const p = strings.profile;
  return (
    <section className="ls-panel">
      <h3 className="ls-panel__title">{p.fairnessTitle}</h3>
      <p className="ls-panel__desc ls-mb-2">{p.fairnessSubtitle}</p>
      {loading ? <LoadingState label={strings.insights.loading} rows={2} /> : error ? <Alert kind="error">{error}</Alert> : data ? (
        <div className="ls-table-wrap">
          <table className="ls-table">
            <thead>
              <tr>
                <th>{p.own}</th>
                <th>{p.teamAverage}</th>
                <th>{p.siteAverage}</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>{p.hours}: <strong>{fmt(data.own.hours)}</strong></td>
                <td>{fmt(data.team_average?.average_hours)}</td>
                <td>{fmt(data.site_average?.average_hours)}</td>
              </tr>
              <tr>
                <td>{p.weekendShifts}: <strong>{fmt(data.own.weekend_shifts)}</strong></td>
                <td>{fmt(data.team_average?.average_weekend_shifts)}</td>
                <td>{fmt(data.site_average?.average_weekend_shifts)}</td>
              </tr>
              <tr>
                <td>{p.nightShifts}: <strong>{fmt(data.own.night_shifts)}</strong></td>
                <td>{fmt(data.team_average?.average_night_shifts)}</td>
                <td>{fmt(data.site_average?.average_night_shifts)}</td>
              </tr>
              <tr>
                <td>{p.overtimeHours}: <strong>{fmt(data.own.overtime_hours)}</strong></td>
                <td>{fmt(data.team_average?.average_overtime_hours)}</td>
                <td>{fmt(data.site_average?.average_overtime_hours)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      ) : <EmptyState message={p.fairnessEmpty} />}
    </section>
  );
}
