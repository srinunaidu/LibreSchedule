// SPDX-License-Identifier: Apache-2.0
import { useCallback, useEffect, useState } from "react";

import { swapsApi, type OpenShiftsOut, type SwapRequest } from "../api/swaps";
import { LoadingState } from "../components/LoadingState";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

function errMsg(e: unknown): string {
  if (e && typeof e === "object" && "detail" in e) {
    const d = (e as { detail?: unknown }).detail;
    if (typeof d === "string") return d;
  }
  return strings.swaps.loadError;
}

export function SwapsPlaceholderPage() {
  const [mine, setMine] = useState<SwapRequest[]>([]);
  const [open, setOpen] = useState<OpenShiftsOut>({ open_shifts: [], giveaways: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<number | string | null>(null);

  // create form
  const [assignmentId, setAssignmentId] = useState("");
  const [kind, setKind] = useState<"swap" | "giveaway">("giveaway");
  const [targetEmployeeId, setTargetEmployeeId] = useState("");
  const [targetAssignmentId, setTargetAssignmentId] = useState("");
  const [reason, setReason] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    const [mineRes, openRes] = await Promise.all([swapsApi.listMine(), swapsApi.listOpenShifts()]);
    if (mineRes.ok) setMine(mineRes.data);
    else setError(errMsg(mineRes.error));
    if (openRes.ok) setOpen(openRes.data);
    else if (mineRes.ok) setError(errMsg(openRes.error));
    setLoading(false);
  }, []);

  useEffect(() => { void load(); }, [load]);

  async function onCreate(e: React.FormEvent) {
    e.preventDefault();
    setNotice(null);
    setError(null);
    const reqAssignment = Number(assignmentId);
    if (!Number.isFinite(reqAssignment) || reqAssignment <= 0) {
      setError(strings.swaps.assignmentIdRequired);
      return;
    }
    setBusy("create");
    const res = await swapsApi.create({
      requester_assignment_id: reqAssignment,
      kind,
      target_employee_id: targetEmployeeId ? Number(targetEmployeeId) : null,
      target_assignment_id: targetAssignmentId ? Number(targetAssignmentId) : null,
      reason: reason || null,
    });
    setBusy(null);
    if (res.ok) {
      setNotice(strings.swaps.created);
      setAssignmentId(""); setTargetEmployeeId(""); setTargetAssignmentId(""); setReason("");
      await load();
    } else {
      setError(errMsg(res.error));
    }
  }

  async function onWithdraw(id: number) {
    setBusy(id); setNotice(null); setError(null);
    const res = await swapsApi.withdraw(id);
    setBusy(null);
    if (res.ok) { setNotice(strings.swaps.withdrawn); await load(); }
    else setError(errMsg(res.error));
  }

  async function onAccept(id: number) {
    setBusy(id); setNotice(null); setError(null);
    const res = await swapsApi.accept(id);
    setBusy(null);
    if (res.ok) { setNotice(strings.swaps.accepted); await load(); }
    else setError(errMsg(res.error));
  }

  async function onClaim(assignmentIdToClaim: number) {
    setBusy(`claim-${assignmentIdToClaim}`); setNotice(null); setError(null);
    const res = await swapsApi.claimOpenShift(assignmentIdToClaim);
    setBusy(null);
    if (res.ok) { setNotice(strings.swaps.claimed); await load(); }
    else setError(errMsg(res.error));
  }

  return (
    <div className="ls-page-stack">
      <PageHeader title={strings.swaps.title} description={strings.swaps.subtitle} />

      {error ? <div className="ls-alert ls-alert--error" role="alert">{error}</div> : null}
      {notice ? <div className="ls-alert ls-alert--success" role="status">{notice}</div> : null}

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h3 className="ls-panel__title">{strings.swaps.createTitle}</h3>
        </div>
        <form className="ls-form" onSubmit={onCreate}>
          <label className="ls-field">
            <span className="ls-field__label">{strings.swaps.yourAssignmentId}</span>
            <input className="ls-input" value={assignmentId} onChange={(e) => setAssignmentId(e.target.value)} inputMode="numeric" placeholder={strings.swaps.assignmentIdPlaceholder} />
          </label>
          <label className="ls-field">
            <span className="ls-field__label">{strings.swaps.kind}</span>
            <select className="ls-input" value={kind} onChange={(e) => setKind(e.target.value as "swap" | "giveaway")}>
              <option value="giveaway">{strings.swaps.giveaway}</option>
              <option value="swap">{strings.swaps.swap}</option>
            </select>
          </label>
          {kind === "swap" ? (
            <>
              <label className="ls-field">
                <span className="ls-field__label">{strings.swaps.targetEmployeeId}</span>
                <input className="ls-input" value={targetEmployeeId} onChange={(e) => setTargetEmployeeId(e.target.value)} inputMode="numeric" />
              </label>
              <label className="ls-field">
                <span className="ls-field__label">{strings.swaps.targetAssignmentId}</span>
                <input className="ls-input" value={targetAssignmentId} onChange={(e) => setTargetAssignmentId(e.target.value)} inputMode="numeric" />
              </label>
            </>
          ) : (
            <label className="ls-field">
              <span className="ls-field__label">{strings.swaps.targetEmployeeIdOptional}</span>
              <input className="ls-input" value={targetEmployeeId} onChange={(e) => setTargetEmployeeId(e.target.value)} inputMode="numeric" />
            </label>
          )}
          <label className="ls-field">
            <span className="ls-field__label">{strings.swaps.reason}</span>
            <input className="ls-input" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} />
          </label>
          <div>
            <button className="ls-button ls-button--primary" type="submit" disabled={busy === "create"}>
              {busy === "create" ? strings.swaps.submitting : strings.swaps.submit}
            </button>
          </div>
        </form>
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h3 className="ls-panel__title">{strings.swaps.myRequests}</h3>
          <button className="ls-button ls-button--secondary" type="button" onClick={() => void load()} disabled={loading}>{strings.swaps.refresh}</button>
        </div>
        {loading ? <LoadingState label={strings.ui.loadingData} /> : mine.length === 0 ? (
          <div className="ls-empty"><p className="ls-empty__message">{strings.swaps.emptyMine}</p></div>
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr><th>ID</th><th>{strings.swaps.kind}</th><th>{strings.swaps.status}</th><th>{strings.swaps.assignment}</th><th>{strings.swaps.target}</th><th>{strings.swaps.actions}</th></tr></thead>
              <tbody>
                {mine.map((r) => (
                  <tr key={r.id}>
                    <td>#{r.id}</td>
                    <td>{r.kind}</td>
                    <td><span className="ls-badge">{r.status}</span></td>
                    <td>{r.requester_assignment_id}</td>
                    <td>{r.target_employee_id ?? "—"}</td>
                    <td>
                      {r.status === "open" ? (
                        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                          <button className="ls-button ls-button--secondary" type="button" disabled={busy === r.id} onClick={() => void onWithdraw(r.id)}>{strings.swaps.withdraw}</button>
                          <button className="ls-button ls-button--primary" type="button" disabled={busy === r.id} onClick={() => void onAccept(r.id)}>{strings.swaps.accept}</button>
                        </div>
                      ) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h3 className="ls-panel__title">{strings.swaps.openShifts}</h3>
        </div>
        {loading ? <LoadingState label={strings.ui.loadingData} /> : open.open_shifts.length === 0 ? (
          <div className="ls-empty"><p className="ls-empty__message">{strings.swaps.emptyOpen}</p></div>
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr><th>{strings.swaps.date}</th><th>{strings.swaps.shift}</th><th>{strings.swaps.week}</th><th>{strings.swaps.actions}</th></tr></thead>
              <tbody>
                {open.open_shifts.map((s) => (
                  <tr key={s.assignment_id}>
                    <td>{s.date}</td>
                    <td>{s.shift_template_name}</td>
                    <td>{s.week_start}</td>
                    <td>
                      <button className="ls-button ls-button--primary" type="button" disabled={busy === `claim-${s.assignment_id}`} onClick={() => void onClaim(s.assignment_id)}>
                        {busy === `claim-${s.assignment_id}` ? strings.swaps.submitting : strings.swaps.claim}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="ls-panel">
        <div className="ls-panel__header">
          <h3 className="ls-panel__title">{strings.swaps.giveaways}</h3>
        </div>
        {loading ? <LoadingState label={strings.ui.loadingData} /> : open.giveaways.length === 0 ? (
          <div className="ls-empty"><p className="ls-empty__message">{strings.swaps.emptyGiveaways}</p></div>
        ) : (
          <div className="ls-table-wrap">
            <table className="ls-table">
              <thead><tr><th>{strings.swaps.date}</th><th>{strings.swaps.shift}</th><th>{strings.swaps.week}</th><th>{strings.swaps.actions}</th></tr></thead>
              <tbody>
                {open.giveaways.map((g) => (
                  <tr key={g.swap_request_id}>
                    <td>{g.date}</td>
                    <td>{g.shift_template_name}</td>
                    <td>{g.week_start}</td>
                    <td>
                      <button className="ls-button ls-button--primary" type="button" disabled={busy === g.swap_request_id} onClick={() => void onAccept(g.swap_request_id)}>
                        {busy === g.swap_request_id ? strings.swaps.submitting : strings.swaps.accept}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
