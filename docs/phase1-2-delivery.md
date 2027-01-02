# Phase 1 & 2 Delivery Notes

Migration: `0021_phase1_2_ops` (revises `0020_schedule_editor_audit`).

## Phase 1
- **Manager scoping**: `manager_scopes` table (site or team per row). Admin API:
  - `GET /api/v1/users/{user_id}/scopes`
  - `PUT /api/v1/users/{user_id}/scopes` (`site_ids`, `team_ids`)
  Managers with no scope rows remain global; scoped managers only see/edit schedules for allowed sites and (within team-only scope) employees in allowed teams. UI on Edit User for Managers.
- **Advanced editor UX**: undo/redo (Ctrl/Cmd+Z, Ctrl/Cmd+Y), multi-select cells with bulk assign/unassign (`POST /schedule-editor/{id}/bulk-cells`), copy day to remaining future days, copy previous week (`action: copy_previous_week`), inline approved-leave/unavailability badges and warning summary, availability/leave details in the edit dialog.
- **Publish approval workflow**: new status `pending_approval`. Manager submits with `POST /schedules/{id}/submit-approval`; Admin approves/rejects with `/approve` and `/reject-approval`; Admin can publish drafts directly. `POST /schedules/bulk-publish` publishes multiple draft/pending schedules and reports per-schedule failures. Schedules UI supports selecting publishable schedules and bulk publish.
- **Advanced audit**:
  - Visual field-diff table in the Admin audit screen plus raw snapshots.
  - Hash chain: `schedule_edit_audits.prev_hash` / `entry_hash` computed on insert; `GET /admin/schedule-audit/verify` recomputes and reports chain validity/broken entry.
  - Rollback: `POST /admin/schedule-audit/{audit_id}/rollback` restores assignment create/update/delete and bulk copy/clear day snapshots on draft schedules with current/future dates, writing a new `rollback` audit entry.
  - Scheduled CSV exports: job kind `schedule_audit.export` writes `data/audit-exports/schedule-audit-*.csv` and prunes files older than `retention_days` (default 30); available in Automation.

## Phase 2
- **Complete swaps UI**: my published assignments picker, swap candidate picker (candidate API now includes `employee_id`), incoming/outgoing request handling, status labels, withdraw/accept/claim flows, open shifts/giveaways sections.
- **Notifications & digests**: notification emails sent for schedule publish/change and swap events; daily/weekly digest job kind `notifications.digest` (payload `{"period": "daily"|"weekly"}`, optional `user_ids`) creates in-app digest and email copy; available in Automation.
- **Availability/time-off enforcement**: schedule editor and legacy schedule assignment writes (plus open-shift assignment) reject edits with `409 availability_conflict` or `409 time_off_conflict`. Editor payload includes approved leave, availability rules, and overrides for the site/week; UI shows leave/unavailable badges and availability info per cell/dialog.
