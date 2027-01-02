// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { Link } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, ROLES, type RoleCode, type User } from "../api";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { ImportLink } from "../components/ImportLink";
import { LinkPanel } from "../components/LinkPanel";
import { LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { strings, t } from "../i18n/strings";
import { formatDateTime, tokenLink } from "../lib/link";
import { roleLabel } from "../lib/roles";
import { unwrap } from "../api/problems";

const PAGE_SIZE = 50;

type StatusFilter = "" | "active" | "inactive";

interface IssuedLink {
  kind: "invite" | "reset";
  email: string;
  url: string;
  expiresAt: string;
}

export function UsersListPage() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [role, setRole] = useState<"" | RoleCode>("");
  const [status, setStatus] = useState<StatusFilter>("");
  const [issued, setIssued] = useState<IssuedLink | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [confirmDeactivate, setConfirmDeactivate] = useState<User | null>(null);

  const listQuery = useQuery({
    queryKey: ["users", page],
    queryFn: () => api.listUsers({ page, page_size: PAGE_SIZE }).then(unwrap),
  });

  const items = listQuery.data?.items ?? [];
  const total = listQuery.data?.total ?? 0;
  const loadedPage = listQuery.data?.page ?? page;
  const loadedPageSize = listQuery.data?.page_size ?? PAGE_SIZE;

  const filtered = items.filter((user) => {
    const query = search.trim().toLowerCase();
    const matchesSearch =
      query === "" ||
      user.email.toLowerCase().includes(query) ||
      (user.display_name ?? "").toLowerCase().includes(query);
    const matchesRole = role === "" || user.role_code === role;
    const matchesStatus =
      status === "" || (status === "active" ? user.active : !user.active);
    return matchesSearch && matchesRole && matchesStatus;
  });

  async function issueLink(user: User, kind: "invite" | "reset") {
    setBusyId(user.id);
    setBanner(null);
    try {
      const result =
        kind === "invite" ? await api.inviteUser(user.id) : await api.resetPassword(user.id);
      if (result.ok) {
        setIssued({
          kind,
          email: user.email,
          url: tokenLink(kind, result.data.token),
          expiresAt: result.data.expires_at,
        });
      } else {
        setBanner(result.error.detail);
      }
    } finally {
      setBusyId(null);
    }
  }

  async function toggleActive(user: User) {
    setBusyId(user.id);
    setBanner(null);
    try {
      const result = await api.updateUser(user.id, { active: !user.active });
      if (result.ok) {
        await queryClient.invalidateQueries({ queryKey: ["users"] });
      } else if (result.status === 409) {
        setBanner(strings.users.lastAdminBlocked);
      } else {
        setBanner(result.error.detail);
      }
    } finally {
      setBusyId(null);
      setConfirmDeactivate(null);
    }
  }

  function renderBody() {
    if (listQuery.isPending) {
      return <LoadingState label={strings.users.loading} />;
    }
    if (listQuery.isError) {
      return (
        <ErrorState
          message={strings.users.error}
          action={
            <button
              className="ls-button ls-button--secondary"
              type="button"
              onClick={() => listQuery.refetch()}
            >
              {strings.common.retry}
            </button>
          }
        />
      );
    }
    if (items.length === 0) {
      return <EmptyState message={strings.users.empty} />;
    }
    if (filtered.length === 0) {
      return <EmptyState message={strings.users.noMatch} />;
    }

    const from = (loadedPage - 1) * loadedPageSize + 1;
    const to = (loadedPage - 1) * loadedPageSize + filtered.length;

    return (
      <>
        <div className="ls-table-wrap">
          <table className="ls-table">
            <thead>
              <tr>
                <th>{strings.users.emailLabel}</th>
                <th>{strings.users.nameLabel}</th>
                <th>{strings.users.employeeLabel}</th>
                <th>{strings.users.roleLabel}</th>
                <th>{strings.users.statusLabel}</th>
                <th>{strings.users.lastLogin}</th>
                <th>{strings.users.actions}</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((user) => (
                <tr key={user.id}>
                  <td>{user.email}</td>
                  <td>{user.display_name ?? "—"}</td>
                  <td>
                    {user.employee_id ? (
                      <Link className="ls-inline-link" to={`/associates/${user.employee_id}`}>
                        #{user.employee_id}
                      </Link>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>{roleLabel(user.role_code)}</td>
                  <td>
                    <span className={`ls-pill ${user.active ? "ls-pill--active" : "ls-pill--inactive"}`}>
                      {user.active ? strings.users.activeStatus : strings.users.inactiveStatus}
                    </span>
                  </td>
                  <td>
                    {user.last_login_at ? formatDateTime(user.last_login_at) : strings.users.neverSignedIn}
                  </td>
                  <td>
                    <Link className="ls-button ls-button--ghost ls-button--sm" to={`/users/${user.id}`}>
                      {strings.users.edit}
                    </Link>
                    <button
                      className="ls-button ls-button--ghost ls-button--sm"
                      type="button"
                      disabled={busyId === user.id}
                      onClick={() => issueLink(user, "invite")}
                    >
                      {strings.users.invite}
                    </button>
                    <button
                      className="ls-button ls-button--ghost ls-button--sm"
                      type="button"
                      disabled={busyId === user.id}
                      onClick={() => issueLink(user, "reset")}
                    >
                      {strings.users.resetPassword}
                    </button>
                    <button
                      className="ls-button ls-button--ghost ls-button--sm"
                      type="button"
                      disabled={busyId === user.id}
                      onClick={() => (user.active ? setConfirmDeactivate(user) : toggleActive(user))}
                    >
                      {user.active ? strings.users.deactivate : strings.users.activate}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="ls-pagination">
          <button
            className="ls-button ls-button--secondary ls-button--sm"
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            {strings.common.previous}
          </button>
          <span className="ls-pagination__info">
            {t(strings.users.pageInfo, { from, to, total })}
          </span>
          <button
            className="ls-button ls-button--secondary ls-button--sm"
            type="button"
            disabled={page * loadedPageSize >= total}
            onClick={() => setPage((p) => p + 1)}
          >
            {strings.common.next}
          </button>
        </div>
      </>
    );
  }

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={strings.users.title}
        description={strings.users.description}
        actions={
          <div className="ls-flex-row">
            <ImportLink type="users" />
            <Link className="ls-button" to="/users/new">
              {strings.users.inviteUser}
            </Link>
          </div>
        }
      />

      {banner ? <Alert kind="error">{banner}</Alert> : null}

      <div className="ls-filter-bar">
        <label className="ls-visually-hidden" htmlFor="users-search">
          {strings.users.searchPlaceholder}
        </label>
        <input
          className="ls-input"
          id="users-search"
          type="search"
          placeholder={strings.users.searchPlaceholder}
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <label className="ls-visually-hidden" htmlFor="users-role">
          {strings.users.roleLabel}
        </label>
        <select
          className="ls-select"
          id="users-role"
          value={role}
          onChange={(event) => setRole(event.target.value as "" | RoleCode)}
        >
          <option value="">{strings.users.allRoles}</option>
          {ROLES.map((r) => (
            <option key={r} value={r}>
              {roleLabel(r)}
            </option>
          ))}
        </select>
        <label className="ls-visually-hidden" htmlFor="users-status">
          {strings.users.statusLabel}
        </label>
        <select
          className="ls-select"
          id="users-status"
          value={status}
          onChange={(event) => setStatus(event.target.value as StatusFilter)}
        >
          <option value="">{strings.users.allStatuses}</option>
          <option value="active">{strings.users.activeStatus}</option>
          <option value="inactive">{strings.users.inactiveStatus}</option>
        </select>
      </div>

      {renderBody()}

      {issued ? (
        <Modal
          title={issued.kind === "invite" ? strings.users.inviteLinkTitle : strings.users.resetLinkTitle}
          onClose={() => setIssued(null)}
        >
          <LinkPanel
            value={issued.url}
            intro={
              issued.kind === "invite" ? strings.users.inviteLinkIntro : strings.users.resetLinkIntro
            }
            expiry={t(strings.users.expiresAt, { date: formatDateTime(issued.expiresAt) })}
          />
        </Modal>
      ) : null}

      {confirmDeactivate ? (
        <Modal
          title={strings.users.confirmDeactivate}
          onClose={() => setConfirmDeactivate(null)}
          actions={
            <>
              <button
                className="ls-button ls-button--secondary"
                type="button"
                onClick={() => setConfirmDeactivate(null)}
              >
                {strings.common.cancel}
              </button>
              <button
                className="ls-button ls-button--danger"
                type="button"
                onClick={() => toggleActive(confirmDeactivate)}
              >
                {strings.users.deactivate}
              </button>
            </>
          }
        >
          <p>{t(strings.users.deactivateConfirm, { email: confirmDeactivate.email })}</p>
        </Modal>
      ) : null}
    </div>
  );
}
