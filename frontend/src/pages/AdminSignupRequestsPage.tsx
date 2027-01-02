// SPDX-License-Identifier: Apache-2.0
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type SignupRequestOut } from "../api";
import { Alert } from "../components/Alert";
import { EmptyState } from "../components/EmptyState";
import { LoadingState } from "../components/LoadingState";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { strings } from "../i18n/strings";

type StatusFilter = "pending" | "approved" | "rejected" | "all";

function statusLabel(status: string): string {
  if (status === "pending") return strings.signupRequests.statusPending;
  if (status === "approved") return strings.signupRequests.statusApproved;
  if (status === "rejected") return strings.signupRequests.statusRejected;
  return status;
}

export function AdminSignupRequestsPage() {
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("pending");
  const [approveTarget, setApproveTarget] = useState<SignupRequestOut | null>(null);
  const [rejectTarget, setRejectTarget] = useState<SignupRequestOut | null>(null);
  const [approveRole, setApproveRole] = useState("ess");
  const [rejectReason, setRejectReason] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ["signup-requests", statusFilter],
    queryFn: async () => {
      const res = await api.listSignupRequests({
        status: statusFilter === "all" ? null : statusFilter,
        page: 1,
        page_size: 100,
      });
      if (!res.ok) throw new Error(res.error.detail || "error");
      return res.data;
    },
  });

  const approve = useMutation({
    mutationFn: async (target: SignupRequestOut) => {
      const res = await api.approveSignupRequest(target.id, { role_code: approveRole });
      if (!res.ok) {
        if (res.status === 409 && res.error.code === "email_exists") {
          throw new Error(strings.signupRequests.emailExists);
        }
        if (res.status === 409) {
          throw new Error(strings.signupRequests.alreadyReviewed);
        }
        throw new Error(res.error.detail || strings.signupRequests.approveFailed);
      }
      return res.data;
    },
    onSuccess: () => {
      setNotice(strings.signupRequests.approved);
      setActionError(null);
      setApproveTarget(null);
      setApproveRole("ess");
      void qc.invalidateQueries({ queryKey: ["signup-requests"] });
    },
    onError: (err: Error) => {
      setActionError(err.message);
    },
  });

  const reject = useMutation({
    mutationFn: async (target: SignupRequestOut) => {
      const reason = rejectReason.trim();
      if (!reason) throw new Error(strings.signupRequests.reasonRequired);
      const res = await api.rejectSignupRequest(target.id, { review_reason: reason });
      if (!res.ok) {
        if (res.status === 409) {
          throw new Error(strings.signupRequests.alreadyReviewed);
        }
        throw new Error(res.error.detail || strings.signupRequests.rejectFailed);
      }
      return res.data;
    },
    onSuccess: () => {
      setNotice(strings.signupRequests.rejected);
      setActionError(null);
      setRejectTarget(null);
      setRejectReason("");
      void qc.invalidateQueries({ queryKey: ["signup-requests"] });
    },
    onError: (err: Error) => {
      setActionError(err.message);
    },
  });

  const items = query.data?.items ?? [];

  return (
    <div className="ls-page-stack">
      <PageHeader
        title={strings.signupRequests.title}
        description={strings.signupRequests.description}
      />

      {notice ? <Alert kind="success">{notice}</Alert> : null}
      {actionError ? <Alert kind="error">{actionError}</Alert> : null}

      <div className="ls-toolbar">
        <label className="ls-field ls-field--narrow">
          <span className="ls-label">{strings.common.status}</span>
          <select
            className="ls-select"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as StatusFilter)}
            aria-label={strings.common.status}
          >
            <option value="pending">{strings.signupRequests.filterPending}</option>
            <option value="approved">{strings.signupRequests.filterApproved}</option>
            <option value="rejected">{strings.signupRequests.filterRejected}</option>
            <option value="all">{strings.signupRequests.filterAll}</option>
          </select>
        </label>
      </div>

      {query.isLoading ? <LoadingState label={strings.signupRequests.loading} /> : null}
      {query.isError ? <Alert kind="error">{strings.signupRequests.error}</Alert> : null}

      {!query.isLoading && !query.isError && items.length === 0 ? (
        <EmptyState message={strings.signupRequests.empty} />
      ) : null}

      {!query.isLoading && !query.isError && items.length > 0 ? (
        <div className="ls-table-wrap">
          <table className="ls-table">
            <thead>
              <tr>
                <th>{strings.signupRequests.name}</th>
                <th>{strings.signupRequests.email}</th>
                <th>{strings.signupRequests.requested}</th>
                <th>{strings.signupRequests.status}</th>
                <th>{strings.signupRequests.actions}</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr key={row.id}>
                  <td>{row.display_name}</td>
                  <td>{row.email}</td>
                  <td>{new Date(row.requested_at).toLocaleString()}</td>
                  <td>
                    <span
                      className={`ls-badge ls-badge--${
                        row.status === "approved"
                          ? "success"
                          : row.status === "rejected"
                            ? "danger"
                            : "warning"
                      }`}
                    >
                      {statusLabel(row.status)}
                    </span>
                  </td>
                  <td>
                    {row.status === "pending" ? (
                      <div className="ls-row-actions">
                        <button
                          className="ls-button ls-button--secondary"
                          type="button"
                          onClick={() => {
                            setActionError(null);
                            setApproveRole("ess");
                            setApproveTarget(row);
                          }}
                        >
                          {strings.signupRequests.approve}
                        </button>
                        <button
                          className="ls-button ls-button--secondary"
                          type="button"
                          onClick={() => {
                            setActionError(null);
                            setRejectReason("");
                            setRejectTarget(row);
                          }}
                        >
                          {strings.signupRequests.reject}
                        </button>
                      </div>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {approveTarget ? (
        <Modal
          title={strings.signupRequests.approveTitle}
          onClose={() => setApproveTarget(null)}
          actions={
            <>
              <button className="ls-button ls-button--secondary" type="button" onClick={() => setApproveTarget(null)}>
                {strings.common.cancel}
              </button>
              <button
                className="ls-button ls-button--primary"
                type="button"
                disabled={approve.isPending}
                onClick={() => approve.mutate(approveTarget)}
              >
                {strings.signupRequests.confirmApprove}
              </button>
            </>
          }
        >
          <p>
            <strong>{approveTarget.display_name}</strong> ({approveTarget.email})
          </p>
          <div className="ls-field">
            <label htmlFor="approve-role">{strings.signupRequests.roleLabel}</label>
            <select
              id="approve-role"
              className="ls-select"
              value={approveRole}
              onChange={(e) => setApproveRole(e.target.value)}
            >
              <option value="ess">{strings.roles.ess}</option>
              <option value="analyst">{strings.roles.analyst}</option>
              <option value="manager">{strings.roles.manager}</option>
              <option value="admin">{strings.roles.admin}</option>
            </select>
          </div>
        </Modal>
      ) : null}

      {rejectTarget ? (
        <Modal
          title={strings.signupRequests.rejectTitle}
          onClose={() => setRejectTarget(null)}
          actions={
            <>
              <button className="ls-button ls-button--secondary" type="button" onClick={() => setRejectTarget(null)}>
                {strings.common.cancel}
              </button>
              <button
                className="ls-button ls-button--primary"
                type="button"
                disabled={reject.isPending}
                onClick={() => reject.mutate(rejectTarget)}
              >
                {strings.signupRequests.confirmReject}
              </button>
            </>
          }
        >
          <p>
            <strong>{rejectTarget.display_name}</strong> ({rejectTarget.email})
          </p>
          <div className="ls-field">
            <label htmlFor="reject-reason">{strings.signupRequests.reasonLabel}</label>
            <textarea
              id="reject-reason"
              className="ls-textarea"
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              rows={3}
              maxLength={500}
            />
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
