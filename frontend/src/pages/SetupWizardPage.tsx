// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useAuth } from "../auth/AuthProvider";
import { setupApi, type PresetMeta, type SetupStatus } from "../api/setup";

type Step = 1 | 2 | 3 | 4 | 5 | 6 | 7;
const STEPS: Array<[Step, string]> = [
  [1, "Org info"],
  [2, "Site"],
  [3, "Teams & roles"],
  [4, "Shifts"],
  [5, "Preset"],
  [6, "Admin account"],
  [7, "Review & finish"],
];

export function SetupWizardPage() {
  const nav = useNavigate();
  const { user } = useAuth();
  const [status, setStatus] = useState<SetupStatus | null>(null);
  const [step, setStep] = useState<Step>(1);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);

  const [orgName, setOrgName] = useState("LibreSchedule");
  const [timezone, setTimezone] = useState("UTC");
  const [siteCode, setSiteCode] = useState("MAIN");
  const [siteName, setSiteName] = useState("Main Site");
  const [teams, setTeams] = useState("GENERAL:General");
  const [roles, setRoles] = useState("STAFF:Staff");
  const [preset, setPreset] = useState("office-mon-fri");
  const [presets, setPresets] = useState<PresetMeta[]>([]);
  const [adminName, setAdminName] = useState(user?.display_name ?? "");

  useEffect(() => { void setupApi.status().then(r => { if (r.ok) setStatus(r.data); }); }, []);
  useEffect(() => { void setupApi.presets().then(r => { if (r.ok) setPresets(r.data.items); }); }, []);
  useEffect(() => { if (user?.display_name) setAdminName(user.display_name); }, [user?.display_name]);

  function parseNamed(s: string): Array<{code:string;name:string}> {
    return s.split(",").map(x => x.trim()).filter(Boolean).map(pair => {
      const [code, ...rest] = pair.split(":");
      return { code: code.trim(), name: (rest.join(":") || code).trim() };
    });
  }

  async function onSkip() {
    setBusy(true); setErr(null);
    const r = await setupApi.complete();
    setBusy(false);
    if (!r.ok) { setErr(r.error.detail ?? r.error.code); return; }
    nav("/dashboard", { replace: true });
  }

  async function onFinish() {
    setBusy(true); setErr(null);
    const teamItems = parseNamed(teams).map(t => ({ site_code: siteCode, code: t.code, name: t.name }));
    const roleItems = parseNamed(roles);
    const payload = {
      preset_code: preset || undefined,
      org: { name: orgName, default_timezone: timezone, brand_name: null },
      site: { code: siteCode, name: siteName, timezone, address: null },
      teams: teamItems,
      job_roles: roleItems,
      admin_profile: { display_name: adminName },
      settings: {
        org: { name: orgName, default_timezone: timezone, brand_name: null },
        workweek: { week_start: "mon", workdays: [1,2,3,4,5] },
      },
    };
    const r = await setupApi.wizard(payload);
    setBusy(false);
    if (!r.ok) { setErr(r.error.detail ?? r.error.code); return; }
    setDone(`Setup complete (created ${r.data.created}, updated ${r.data.updated}, skipped ${r.data.skipped}).`);
    setTimeout(() => nav("/dashboard", { replace: true }), 800);
  }

  const canNext = () => {
    if (step === 1) return orgName.trim() && timezone.trim();
    if (step === 2) return siteCode.trim() && siteName.trim() && timezone.trim();
    if (step === 6) return adminName.trim().length > 0;
    return true;
  };

  return (
    <div style={{ maxWidth: 760, margin: "0 auto", padding: 24 }}>
      <h1>Setup wizard</h1>
      <p>Configure your organisation. You can skip and finish later.</p>
      {status?.configured && <p role="status">Org is already configured — you can re-apply (idempotent) or go back.</p>}
      <ol style={{ display: "flex", gap: 8, flexWrap: "wrap", listStyle: "none", padding: 0 }}>
        {STEPS.map(([n, label]) => (
          <li key={n} style={{ fontWeight: n === step ? 700 : 400 }}>
            <button type="button" onClick={() => setStep(n)} aria-current={n === step ? "step" : undefined}>
              {n}. {label}
            </button>
          </li>
        ))}
      </ol>

      {err && <div role="alert" style={{ color: "crimson" }}>{err}</div>}
      {done && <div role="status">{done}</div>}

      {step === 1 && (
        <section>
          <h2>Org info</h2>
          <label>Organisation name <input value={orgName} onChange={e => setOrgName(e.target.value)} /></label>
          <br />
          <label>Default timezone (IANA) <input value={timezone} onChange={e => setTimezone(e.target.value)} /></label>
        </section>
      )}
      {step === 2 && (
        <section>
          <h2>Site</h2>
          <label>Site code <input value={siteCode} onChange={e => setSiteCode(e.target.value)} /></label>
          <br />
          <label>Site name <input value={siteName} onChange={e => setSiteName(e.target.value)} /></label>
          <br />
          <label>Site timezone <input value={timezone} onChange={e => setTimezone(e.target.value)} /></label>
        </section>
      )}
      {step === 3 && (
        <section>
          <h2>Teams & job roles</h2>
          <p>Comma-separated <code>{"CODE:Name"}</code> pairs.</p>
          <label>Teams <input value={teams} onChange={e => setTeams(e.target.value)} style={{ width: "100%" }} /></label>
          <br />
          <label>Job roles <input value={roles} onChange={e => setRoles(e.target.value)} style={{ width: "100%" }} /></label>
        </section>
      )}
      {step === 4 && (
        <section>
          <h2>Shifts</h2>
          <p>Shift blocks/templates come from the selected preset (next step). You can refine them later in Org settings.</p>
        </section>
      )}
      {step === 5 && (
        <section>
          <h2>Preset</h2>
          <p>Choose a starting preset (idempotent; creates missing config only).</p>
          {presets.map(p => (
            <label key={p.code} style={{ display: "block", margin: "8px 0" }}>
              <input type="radio" name="preset" value={p.code} checked={preset === p.code} onChange={() => setPreset(p.code)} />{" "}
              <strong>{p.name}</strong> — {p.description}
            </label>
          ))}
          <label style={{ display: "block", margin: "8px 0" }}>
            <input type="radio" name="preset" value="" checked={preset === ""} onChange={() => setPreset("")} />{" "}
            <strong>No preset</strong> — use values entered above only
          </label>
        </section>
      )}
      {step === 6 && (
        <section>
          <h2>Admin account</h2>
          <p>Edit your display name (current admin only). Other admins are managed in Users.</p>
          <label>Display name <input value={adminName} onChange={e => setAdminName(e.target.value)} /></label>
        </section>
      )}
      {step === 7 && (
        <section>
          <h2>Review & finish</h2>
          <ul>
            <li>Org: {orgName} ({timezone})</li>
            <li>Site: {siteCode} — {siteName}</li>
            <li>Teams: {teams || "(none)"}</li>
            <li>Roles: {roles || "(none)"}</li>
            <li>Preset: {preset || "(none)"}</li>
            <li>Admin: {adminName}</li>
          </ul>
          <button type="button" onClick={onFinish} disabled={busy}>{busy ? "Applying..." : "Finish setup"}</button>
        </section>
      )}

      <div style={{ marginTop: 24, display: "flex", gap: 8 }}>
        <button type="button" onClick={() => setStep(s => Math.max(1, s - 1) as Step)} disabled={step === 1}>Back</button>
        <button type="button" onClick={() => setStep(s => Math.min(7, s + 1) as Step)} disabled={step === 7 || !canNext()}>Next</button>
        <button type="button" onClick={onSkip} disabled={busy}>Skip and configure later</button>
      </div>
    </div>
  );
}
