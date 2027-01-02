# Sample data seeder

`backend/libreschedule/sample_data.py` idempotently seeds a demo workforce into the database selected by `DATABASE_URL` (via `libreschedule.config.get_settings` / `libreschedule.db.get_engine`). It never reads or prints secrets and never creates, alters, or prints user passwords or admin credentials.

## What it creates

- The chosen org preset (`office-mon-fri` default; `24x7-shift-ops`; `retail-7day`) applied with the diffing/idempotent `services.setup.apply_config` — site, team, job role, shift blocks, templates, pattern, settings. Skipped with `--skip-preset`.
- Sample skills `FIRST_AID`, `FORKLIFT`, `CUSTOMER_SERVICE` (created if missing).
- `SAMPLE-0001`…`SAMPLE-NNNN` employees (`sample.employeeN@example.com`) on the preset's site/team/role, with two employee skills each.
- Pattern assignments for the first ~75% of sample employees (effective from the anchor Monday).
- 2–3 weekly availability rules per sample employee (one unavailable weekday, weekend available windows).
- Time-off types `VACATION` and `SICK`, plus six requests spanning submitted / approved / declined / cancelled (approved requests get `time_off_days` rows).
- Demand history for every team/role/shift-block combination in the preset pattern, for the N weeks before the current week (7 days per week, deterministic headcount 1–6), via the idempotent `services.demand.upsert_rows`.

All anchors are deterministic from `--start-date` (default: Monday of the current UTC week; any date is snapped to its Monday).

## Local use

Requires a reachable PostgreSQL with migrations applied (`alembic upgrade head`).

```bash
cd backend
.venv/bin/python -m libreschedule.sample_data --dry-run
.venv/bin/python -m libreschedule.sample_data --preset office-mon-fri --employees 12 --weeks 4
```

Options:

| Flag | Default | Meaning |
| --- | --- | --- |
| `--preset` | `office-mon-fri` | `office-mon-fri`, `24x7-shift-ops`, or `retail-7day` |
| `--employees` | `12` | Number of `SAMPLE-*` employees to ensure |
| `--weeks` | `4` | Weeks of demand history before the current week |
| `--start-date` | Monday of current UTC week | Anchor date (`YYYY-MM-DD`), snapped to Monday |
| `--dry-run` | off | Performs all writes then rolls back; prints the would-be summary |
| `--skip-preset` | off | Do not apply preset config; resolve existing site/team/job role/pattern by code (fallback: first existing) |

Output is one JSON object on stdout with `ok: true` and counts (`employees_created`, `employees_skipped`, `employees_total`, `skills_created`, `assignments_created`, `availability_rules_created`, `time_off_created`, `demand_rows_created`, `demand_rows_updated`, …). Errors print JSON `{ "ok": false, "error": ... }` on stderr and exit with code `2`.

## Production use

Take a database backup first. Run inside the `api` container (it already has `DATABASE_URL`):

```bash
cd /opt/libreschedule/src
./deploy/backup.sh   # or pg_dump as usual
docker compose -p libreschedule-prod --env-file /opt/libreschedule/env/prod.env \
  -f deploy/docker-compose.yml exec api python -m libreschedule.sample_data --dry-run
docker compose -p libreschedule-prod --env-file /opt/libreschedule/env/prod.env \
  -f deploy/docker-compose.yml exec api python -m libreschedule.sample_data \
  --preset office-mon-fri --employees 12 --weeks 4
```

Notes for an already-configured production org:

- By default the preset is applied with `apply_config`, which only creates/updates matching codes and settings; it does not delete data. It can update the `org`/`workweek`/defaults settings and `MAIN` entities owned by the preset, which is why a backup first is recommended.
- Use `--skip-preset` to leave existing config and settings untouched. The seeder then resolves the preset's site/team/job-role/pattern codes from the current org, falling back to the first existing site/team/role (and any pattern on that site), and skips demand history if no team/block exists. If the org has no site/role at all it exits `2` with `org_not_configured`.
- Existing admin users, passwords, and `prod.env` are never modified. Approved sample requests reference an existing active admin as decider when one exists.

## Idempotency

Reruns never duplicate entities; natural keys are checked first:

- preset entities: by code (via `apply_config` diffing)
- skills: by `skills.code`
- employees: by `employee_number` (`SAMPLE-*`); skipped if that email already belongs to another employee
- employee skills: `(employee_id, skill_id)`
- pattern assignments: any overlapping assignment for the employee
- availability rules: any overlapping same-weekday/same-kind rule
- time-off types: by `code`; requests: `(employee_id, type_id, start_date, end_date)`
- demand history: upsert on `(team_id, job_role_id, shift_block_id, date)` — identical reruns report `demand_rows_skipped`

A second identical run reports `*_created: 0` and the same skipped counts. `--dry-run` leaves no rows behind because the transaction is rolled back.

## Cleanup

There is no reset flag (to avoid deleting non-sample data). Preferred rollback is restoring the pre-seed backup (`deploy/restore.sh`), or deleting sample rows in dependency order inside a transaction:

1. `time_off_days`, then `time_off_requests` for employees with `employee_number LIKE 'SAMPLE-%'`
2. `availability_rules`, `pattern_assignments`, `employee_skills` for those employees
3. `employees` where `employee_number LIKE 'SAMPLE-%'`
4. `demand_history` rows created for the sample team/role/block (verify they are sample rows before deleting)
5. Optionally `time_off_types` (`VACATION`, `SICK`), `skills` (`FIRST_AID`, `FORKLIFT`, `CUSTOMER_SERVICE`), and the preset entities only if nothing else uses them

Never drop roles/users or edit admin credentials as part of cleanup.


## Validation workforce loader

For validation/demo environments that need at least 500 realistic employees, use the dedicated idempotent loader instead of the generic demo seeder:

```bash
# dry-run (transaction rolled back)
docker compose -p libreschedule-prod --env-file /opt/libreschedule/env/prod.env \
  -f deploy/docker-compose.yml exec api \
  python -m libreschedule.validation_employees --count 500

# apply
docker compose -p libreschedule-prod --env-file /opt/libreschedule/env/prod.env \
  -f deploy/docker-compose.yml exec api \
  python -m libreschedule.validation_employees --apply --count 500
```

It updates `SAMPLE-0001..NNNN` in place with unique realistic names, unique `@openschedule.in` work emails, two operational sites (Bengaluru/Mumbai, `Asia/Kolkata`), six site teams, five job roles, eight skills (3 per employee), contracted/max weekly hours, and seniority dates. Reruns update the same rows without duplicating employees, teams, roles, or skills. It never touches users, passwords, schedules, or environment files.
