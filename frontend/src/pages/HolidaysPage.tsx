// SPDX-License-Identifier: Apache-2.0
/* eslint-disable @typescript-eslint/no-explicit-any */
import { useEffect, useMemo, useState } from "react";

import { asRoleCode } from "../api";
import { holidaysApi, type HolidayRow } from "../api/holidays";
import { orgApi } from "../api/org";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { ImportLink } from "../components/ImportLink";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/ui";
import { strings } from "../i18n/strings";

type SiteOpt = { id: number; name: string; code: string };

function ymNow(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

function monthRange(ym: string): { date_from: string; date_to: string } {
  const [y, m] = ym.split("-").map(Number);
  const last = new Date(y, m, 0).getDate();
  return {
    date_from: `${ym}-01`,
    date_to: `${ym}-${String(last).padStart(2, "0")}`,
  };
}

export function HolidaysPage() {
  const { user } = useAuth();
  const isAdmin = user ? asRoleCode(user.role_code) === "admin" : false;
  const t = strings.holidays;

  const [sites, setSites] = useState<SiteOpt[]>([]);
  const [siteId, setSiteId] = useState<number | "">("");
  const [month, setMonth] = useState(ymNow());
  const [q, setQ] = useState("");
  const [items, setItems] = useState<HolidayRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);

  // form
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<HolidayRow | null>(null);
  const [formDate, setFormDate] = useState("");
  const [formName, setFormName] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      const res = await orgApi.list("sites", { page: 1, page_size: 100, archived: false });
      if (res.ok) {
        const opts = (res.data.items || []).map((s: any) => ({ id: s.id, name: s.name, code: s.code }));
        setSites(opts);
        if (opts.length > 0) setSiteId((prev) => (prev === "" ? opts[0].id : prev));
      }
    })();
  }, []);

  async function load() {
    setLoading(true);
    setError(null);
    setForbidden(false);
    const range = monthRange(month);
    const params: Record<string, any> = { ...range, page: 1, page_size: 100 };
    if (siteId !== "") params.site_id = siteId;
    if (q.trim()) params.q = q.trim();
    const res = await holidaysApi.list(params);
    if (res.ok) {
      setItems(res.data.items || []);
    } else {
      if ((res.error as any).status === 403) setForbidden(true);
      else setError(t.loadError);
    }
    setLoading(false);
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [siteId, month]);

  function startAdd() {
    setEditing(null);
    setFormDate(monthRange(month).date_from);
    setFormName("");
    setFormError(null);
    setNotice(null);
    setShowForm(true);
  }

  function startEdit(row: HolidayRow) {
    setEditing(row);
    setFormDate(row.date);
    setFormName(row.name);
    setFormError(null);
    setNotice(null);
    setShowForm(true);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (siteId === "") return;
    setSaving(true);
    setFormError(null);
    setNotice(null);
    const body = { site_id: Number(siteId), date: formDate, name: formName.trim() };
    const res = editing
      ? await holidaysApi.update(editing.id, body)
      : await holidaysApi.create(body);
    if (res.ok) {
      setNotice(t.saved);
      setEditing(null);
      setFormName("");
      setShowForm(false);
      await load();
    } else {
      if ((res.error as any).status === 409) setFormError(t.duplicateDate);
      else if ((res.error as any).status === 422) {
        const msg =
          (res.error as any).errors?.find((er: any) => er.field === "name" || er.field === "date")?.message ||
          t.saveError;
        setFormError(String(msg));
      } else {
        setFormError(t.saveError);
      }
    }
    setSaving(false);
  }

  async function onDelete(row: HolidayRow) {
    if (!window.confirm(t.deleteConfirm)) return;
    setNotice(null);
    const res = await holidaysApi.remove(row.id);
    if (res.ok) {
      setNotice(t.deleted);
      await load();
    } else {
      setError(t.deleteError);
    }
  }

  const siteName = useMemo(() => {
    const s = sites.find((x) => x.id === siteId);
    return s ? `${s.name} (${s.code})` : "";
  }, [sites, siteId]);

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={t.title}
        description={t.intro}
        actions={
          <>
            <ImportLink type="holidays" />
            {isAdmin ? (
              <Button onClick={startAdd} disabled={siteId === ""}>
                {t.add}
              </Button>
            ) : null}
          </>
        }
      />

      {!isAdmin ? (
        <Alert kind="info">
          <span role="status">{t.readOnly}</span>
        </Alert>
      ) : null}

      <div className="ls-panel ls-filter-bar">
        <label className="ls-field">
          <span className="ls-label">{t.site}</span>
          <select
            className="ls-select"
            aria-label={t.site}
            value={siteId}
            onChange={(e) => setSiteId(e.target.value ? Number(e.target.value) : "")}
          >
            <option value="">{t.selectSite}</option>
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name} ({s.code})
              </option>
            ))}
          </select>
        </label>
        <label className="ls-field">
          <span className="ls-label">{t.from}</span>
          <input
            className="ls-input"
            aria-label={t.from}
            type="month"
            value={month}
            onChange={(e) => setMonth(e.target.value || ymNow())}
          />
        </label>
        <label className="ls-field">
          <span className="ls-label">{t.search}</span>
          <input
            className="ls-input"
            aria-label={t.search}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
        </label>
        <Button variant="secondary" onClick={() => void load()}>
          {strings.common.apply}
        </Button>
      </div>

      {notice ? <Alert kind="success">{notice}</Alert> : null}
      {error ? <Alert kind="error">{error}</Alert> : null}
      {forbidden ? <Alert kind="error">{strings.errors.forbiddenTitle}</Alert> : null}

      {isAdmin && showForm ? (
        <form onSubmit={submit} className="ls-panel ls-form">
          <h2 className="ls-panel__title">{editing ? t.edit : t.add}</h2>
          {siteName ? <p className="ls-muted ls-mb-0">{siteName}</p> : null}
          <div className="ls-flex-row ls-flex-row--end">
            <div className="ls-field">
              <label className="ls-label" htmlFor="holiday-date">
                {t.date}
              </label>
              <input
                id="holiday-date"
                className="ls-input"
                type="date"
                value={formDate}
                onChange={(e) => setFormDate(e.target.value)}
                required
              />
            </div>
            <div className="ls-field ls-field--grow">
              <label className="ls-label" htmlFor="holiday-name">
                {t.name}
              </label>
              <input
                id="holiday-name"
                className="ls-input"
                value={formName}
                onChange={(e) => setFormName(e.target.value)}
                required
                maxLength={255}
              />
            </div>
          </div>
          {formError ? <Alert kind="error">{formError}</Alert> : null}
          <div className="ls-form-actions">
            <Button type="submit" disabled={saving || siteId === ""}>
              {t.save}
            </Button>
            <Button
              variant="secondary"
              onClick={() => {
                setEditing(null);
                setFormName("");
                setFormDate("");
                setFormError(null);
                setShowForm(false);
              }}
            >
              {t.cancel}
            </Button>
          </div>
        </form>
      ) : null}

      {loading ? (
        <LoadingState label={t.loading} />
      ) : !forbidden ? (
        items.length === 0 ? (
          <EmptyState message={t.empty} />
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead>
                <tr>
                  <th>{t.date}</th>
                  <th>{t.name}</th>
                  {isAdmin ? <th>{strings.common.actions}</th> : null}
                </tr>
              </thead>
              <tbody>
                {items.map((h) => (
                  <tr key={h.id}>
                    <td>{h.date}</td>
                    <td>
                      <strong>{h.name}</strong>
                    </td>
                    {isAdmin ? (
                      <td>
                        <div className="ls-row-actions">
                          <Button variant="secondary" size="sm" onClick={() => startEdit(h)}>
                            {t.edit}
                          </Button>
                          <Button variant="danger" size="sm" onClick={() => void onDelete(h)}>
                            {t.delete}
                          </Button>
                        </div>
                      </td>
                    ) : null}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      ) : null}
    </div>
  );
}
