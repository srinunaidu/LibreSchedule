# Advanced Schedule Editor & Schedule Edit Audit

## Roles

- **Manager** (`manager`, seeded by migration `0020_schedule_editor_audit`): operational planning role. Has the same planning/workforce/schedule permissions as Analyst plus the advanced schedule editor.
- **Admin**: full access, including the advanced editor and the complete schedule edit audit.
- **Analyst / ESS**: cannot use the advanced editor or the complete schedule edit audit. Legacy schedule audit entries (`schedule.*`, `open_shift.*`) are no longer exposed through the scoped Analyst `/audit` view.

## Advanced editor

Route: `/schedules/:scheduleId/editor` (Admin + Manager only).

APIs (permission in parentheses):

- `GET /api/v1/schedule-editor/{schedule_id}` (`schedule_editor.read`)
- `POST /api/v1/schedule-editor/{schedule_id}/assignments` (`schedule_editor.write`)
- `PATCH /api/v1/schedule-editor/{schedule_id}/assignments/{assignment_id}` (`schedule_editor.write`)
- `DELETE /api/v1/schedule-editor/{schedule_id}/assignments/{assignment_id}` (`schedule_editor.write`)
- `POST /api/v1/schedule-editor/{schedule_id}/bulk` (`schedule_editor.bulk`) — `copy_day` / `clear_day`

Features:

- Draft-only editing; published/archived schedules are read-only.
- Past dates are locked (UTC today is the earliest editable date). The UI disables past-date cells and the API rejects changes with `409 past_date_locked` on create, update, delete, bulk operations, and legacy schedule/open-shift assignment mutations.
- Optional change reason is stored with every edit.
- Bulk day actions: copy a source day to a future target day (with optional replacement) and clear a future target day.
- Every change writes an immutable `schedule_edit_audits` row with actor, role, request ID, IP/user agent when available, before/after snapshots, schedule/site/week/assignment/edit date, reason, and timestamp.

## Complete schedule edit audit (Admin only)

Route: `/admin/schedule-audit`. APIs:

- `GET /api/v1/admin/schedule-audit` (`schedule_audit.read`)
- `GET /api/v1/admin/schedule-audit/export` (`schedule_audit.export`)

Filters: schedule, site, week start, assignment, edit-date range, action, actor, created-at range.

The `schedule_edit_audits` table is append-only: a database trigger rejects `UPDATE` and `DELETE`. Reference IDs are stored as snapshots without foreign keys so audit history survives assignment/schedule deletion.

Actions recorded: `schedule.create`, `schedule.publish`, `schedule.archive`, `schedule.new_version`, `schedule.delete`, `assignment.create`, `assignment.update`, `assignment.delete`, `bulk.copy_day`, `bulk.clear_day`.
