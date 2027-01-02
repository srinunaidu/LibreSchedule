// SPDX-License-Identifier: Apache-2.0
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, asRoleCode, ROLES, type RoleCode, type User } from "../api";
import { adminApi } from "../api/admin";
import { orgApi } from "../api/org";
import { unwrap } from "../api/problems";
import { useAuth } from "../auth/AuthProvider";
import { Alert } from "../components/Alert";
import { LinkPanel } from "../components/LinkPanel";
import { strings, t } from "../i18n/strings";
import { formatDateTime, tokenLink } from "../lib/link";
import { roleLabel } from "../lib/roles";

export function EditUserPage() {
  const { userId } = useParams();
  const id = Number(userId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user: currentUser, signOut } = useAuth();

  const [role, setRole] = useState<RoleCode>("analyst");
  const [active, setActive] = useState(true);
  const [displayName, setDisplayName] = useState("");
  const [employeeId, setEmployeeId] = useState("");
  const [saving, setSaving] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [issued, setIssued] = useState<{ url: string; expiresAt: string } | null>(null);
  const [sites, setSites] = useState<Array<{ id: number; name: string }>>([]);
  const [teams, setTeams] = useState<Array<{ id: number; name: string; site_id?: number }>>([]);
  const [scopeSiteIds, setScopeSiteIds] = useState<number[]>([]);
  const [scopeTeamIds, setScopeTeamIds] = useState<number[]>([]);

  const userQuery = useQuery({
    queryKey: ["users", id],
    queryFn: () => api.getUser(id).then(unwrap),
  });

  const loaded = userQuery.data;

  useEffect(() => {
    if (loaded) {
      setRole(asRoleCode(loaded.role_code));
      setActive(loaded.active);
      setDisplayName(loaded.display_name ?? "");
      setEmployeeId(loaded.employee_id != null ? String(loaded.employee_id) : "");
    }
  }, [loaded]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      const [sitesRes, teamsRes] = await Promise.all([
        orgApi.list("sites", { page: 1, page_size: 200, archived: false }),
        orgApi.list("teams", { page: 1, page_size: 500, archived: false }),
      ]);
      if (cancelled) return;
      if (sitesRes.ok) {
        setSites(
          ((sitesRes.data.items ?? []) as Array<Record<string, unknown>>).map((row) => ({
            id: Number(row.id),
            name: String(row.name ?? row.code ?? row.id),
          })),
        );
      }
      if (teamsRes.ok) {
        setTeams(
          ((teamsRes.data.items ?? []) as Array<Record<string, unknown>>).map((row) => ({
            id: Number(row.id),
            name: String(row.name ?? row.code ?? row.id),
            site_id: row.site_id != null ? Number(row.site_id) : undefined,
          })),
        );
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!loaded || loaded.role_code !== "manager") return;
    let cancelled = false;
    void adminApi.getUserScopes(loaded.id).then((res) => {
      if (!cancelled && res.ok) {
        setScopeSiteIds(res.data.site_ids);
        setScopeTeamIds(res.data.team_ids);
      }
    });
    return () => {
      cancelled = true;
    };
  }, [loaded]);

  async function onSave(event: FormEvent) {
    event.preventDefault();
    if (!loaded) {
      return;
    }
    setBanner(null);
    setSuccess(null);
    setSaving(true);
    try {
      const trimmedEmployee = employeeId.trim();
      let nextEmployeeId: number | null = null;
      if (trimmedEmployee !== "") {
        const parsed = Number(trimmedEmployee);
        if (!Number.isInteger(parsed) || parsed <= 0) {
          setBanner(strings.users.employeeInvalid);
          return;
        }
        nextEmployeeId = parsed;
      }
      const body: {
        role_code?: string;
        active?: boolean;
        display_name?: string | null;
        employee_id?: number | null;
      } = {};
      if (role !== loaded.role_code) {
        body.role_code = role;
      }
      if (active !== loaded.active) {
        body.active = active;
      }
      if (displayName !== (loaded.display_name ?? "")) {
        body.display_name = displayName.trim() || null;
      }
      if (nextEmployeeId !== (loaded.employee_id ?? null)) {
        body.employee_id = nextEmployeeId;
      }
      if (Object.keys(body).length === 0) {
        return;
      }
      const result = await api.updateUser(id, body);
      if (!result.ok) {
        if (result.error.code === "conflict" && result.error.detail.includes("last active")) {
          setBanner(strings.users.lastAdminBlocked);
        } else if (result.error.code === "conflict") {
          setBanner(strings.users.employeeConflict);
        } else {
          setBanner(result.error.detail);
        }
        return;
      }
      if (result.data.role_code === "manager") {
        const scopeRes = await adminApi.updateUserScopes(id, {
          site_ids: scopeSiteIds,
          team_ids: scopeTeamIds,
        });
        if (!scopeRes.ok) {
          setBanner(scopeRes.error.detail || strings.users.scopesSaved);
          return;
        }
        setSuccess(strings.users.scopesSaved);
      } else {
        setSuccess(strings.users.roleChangeSaved);
      }
      await queryClient.invalidateQueries({ queryKey: ["users"] });
      if (result.data.active === false && currentUser?.id === result.data.id) {
        await signOut();
        navigate("/signin", { replace: true });
      }
    } finally {
      setSaving(false);
    }
  }

  async function issueReset(user: User) {
    setBanner(null);
    const result = await api.resetPassword(user.id);
    if (result.ok) {
      setIssued({ url: tokenLink("reset", result.data.token), expiresAt: result.data.expires_at });
    } else {
      setBanner(result.error.detail);
    }
  }

  if (userQuery.isPending) {
    return <div className="ls-empty">{strings.users.loading}</div>;
  }
  if (userQuery.isError || !loaded) {
    return (
      <div className="ls-empty">
        <p>{strings.users.error}</p>
        <button
          className="ls-button ls-button--secondary"
          type="button"
          onClick={() => userQuery.refetch()}
        >
          {strings.common.retry}
        </button>
      </div>
    );
  }

  return (
    <div className="ls-page-stack">
      <header className="ls-page-header">
        <div>
          <h2 className="ls-page-header__title">{strings.users.editTitle}</h2>
          <p className="ls-page-header__desc">{loaded.email}</p>
        </div>
        <Link className="ls-button ls-button--secondary" to="/users">
          {strings.users.backToList}
        </Link>
      </header>

      {banner ? <Alert kind="error">{banner}</Alert> : null}
      {success ? <Alert kind="success">{success}</Alert> : null}

      <form className="ls-panel ls-form" onSubmit={onSave}>
        <div className="ls-field">
          <label className="ls-label" htmlFor="edit-name">
            {strings.users.nameLabel}
          </label>
          <input
            className="ls-input"
            id="edit-name"
            type="text"
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
          />
        </div>
        <div className="ls-field">
          <label className="ls-label" htmlFor="edit-employee">
            {strings.users.employeeIdLabel}
          </label>
          <input
            className="ls-input"
            id="edit-employee"
            type="number"
            min={1}
            step={1}
            value={employeeId}
            onChange={(event) => setEmployeeId(event.target.value)}
          />
          <p className="ls-muted">{strings.users.employeeIdHint}</p>
          {loaded.employee_id != null ? (
            <Link className="ls-inline-link" to={`/associates/${loaded.employee_id}`}>
              {strings.users.viewAssociate} #{loaded.employee_id}
            </Link>
          ) : null}
        </div>
        <div className="ls-field">
          <label className="ls-label" htmlFor="edit-role">
            {strings.users.roleLabel}
          </label>
          <select
            className="ls-select"
            id="edit-role"
            value={role}
            onChange={(event) => setRole(event.target.value as RoleCode)}
          >
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {roleLabel(r)}
              </option>
            ))}
          </select>
        </div>
        {role === "manager" ? (
          <fieldset className="ls-field">
            <legend className="ls-label">{strings.users.scopesTitle}</legend>
            <p className="ls-muted">{strings.users.scopesHint}</p>
            <div>
              <strong>{strings.users.scopesSites}</strong>
              {sites.length === 0 ? <p className="ls-muted">{strings.users.scopesNoSites}</p> : null}
              <div className="ls-flex-row" style={{ flexWrap: "wrap", gap: 10 }}>
                {sites.map((site) => (
                  <label key={site.id} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <input
                      type="checkbox"
                      checked={scopeSiteIds.includes(site.id)}
                      onChange={(event) =>
                        setScopeSiteIds((prev) =>
                          event.target.checked
                            ? [...new Set([...prev, site.id])]
                            : prev.filter((sid) => sid !== site.id),
                        )
                      }
                    />
                    <span>{site.name}</span>
                  </label>
                ))}
              </div>
            </div>
            <div>
              <strong>{strings.users.scopesTeams}</strong>
              {teams.length === 0 ? <p className="ls-muted">{strings.users.scopesNoTeams}</p> : null}
              <div className="ls-flex-row" style={{ flexWrap: "wrap", gap: 10 }}>
                {teams.map((team) => (
                  <label key={team.id} style={{ display: "flex", gap: 6, alignItems: "center" }}>
                    <input
                      type="checkbox"
                      checked={scopeTeamIds.includes(team.id)}
                      onChange={(event) =>
                        setScopeTeamIds((prev) =>
                          event.target.checked
                            ? [...new Set([...prev, team.id])]
                            : prev.filter((tid) => tid !== team.id),
                        )
                      }
                    />
                    <span>{team.name}</span>
                  </label>
                ))}
              </div>
            </div>
          </fieldset>
        ) : null}
        <div className="ls-field">
          <label className="ls-label" htmlFor="edit-status">
            {strings.users.statusLabel}
          </label>
          <select
            className="ls-select"
            id="edit-status"
            value={active ? "active" : "inactive"}
            onChange={(event) => setActive(event.target.value === "active")}
          >
            <option value="active">{strings.users.activeStatus}</option>
            <option value="inactive">{strings.users.inactiveStatus}</option>
          </select>
        </div>
        <div>
          <button className="ls-button" type="submit" disabled={saving}>
            {strings.users.save}
          </button>
        </div>
      </form>

      <div className="ls-mt-6">
        <button
          className="ls-button ls-button--secondary"
          type="button"
          onClick={() => issueReset(loaded)}
        >
          {strings.users.resetPassword}
        </button>
      </div>

      {issued ? (
        <LinkPanel
          value={issued.url}
          intro={strings.users.resetLinkIntro}
          expiry={t(strings.users.expiresAt, { date: formatDateTime(issued.expiresAt) })}
        />
      ) : null}
    </div>
  );
}
