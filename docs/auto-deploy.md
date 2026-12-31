# Auto-deploy (single host)

`deploy/auto-deploy.sh` performs a safe, repeatable deploy of the Docker Compose stack on a single host (VPS). It does **not** print secret values or env-file contents.

## What it does

1. Refuses to run if the working tree is dirty.
2. `git fetch --prune` then `git pull --ff-only`.
3. `docker compose -p <project> --env-file <env> -f <compose> pull || true` (best effort; supports local-only builds).
4. `docker compose -p <project> --env-file <env> -f <compose> up -d --build`.
5. Waits for `http://localhost:${WEB_PORT:-8080}/healthz` and `/readyz` (WEB_PORT read from the env file when not set; default 8080).
6. Prints the deployed git SHA.

## Manual use (VPS)

```bash
cd /opt/libreschedule
./deploy/auto-deploy.sh \
  --project libreschedule \
  --env-file /opt/libreschedule/.env \
  --compose-file deploy/docker-compose.yml \
  --app-dir /opt/libreschedule
```

Dry run (prints actions only, no changes):

```bash
./deploy/auto-deploy.sh --project libreschedule --env-file /opt/libreschedule/.env --dry-run
```

Flags can also be set via env: `PROJECT`, `ENV_FILE`, `COMPOSE_FILE` (default `deploy/docker-compose.yml`), `APP_DIR` (default repo root), `HEALTH_TIMEOUT` (default 120s).

## Cron example

Run from cron (use a lock to prevent overlap). Example: every 5 minutes, log to a file:

```cron
*/5 * * * * cd /opt/libreschedule && flock -n /tmp/libreschedule-deploy.lock ./deploy/auto-deploy.sh --project libreschedule --env-file /opt/libreschedule/.env >> /var/log/libreschedule-deploy.log 2>&1
```

Review logs on the host; logs should not contain secrets (the script never prints env-file contents).

## systemd timer example (alternative)

`/etc/systemd/system/libreschedule-deploy.service`:

```ini
[Unit]
Description=LibreSchedule auto-deploy
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=oneshot
WorkingDirectory=/opt/libreschedule
ExecStart=/usr/bin/flock -n /tmp/libreschedule-deploy.lock /opt/libreschedule/deploy/auto-deploy.sh --project libreschedule --env-file /opt/libreschedule/.env
```

`/etc/systemd/system/libreschedule-deploy.timer`:

```ini
[Unit]
Description=Run LibreSchedule auto-deploy periodically

[Timer]
OnCalendar=*:0/5
Persistent=true
Unit=libreschedule-deploy.service

[Install]
WantedBy=timers.target
```

Enable with `systemctl daemon-reload && systemctl enable --now libreschedule-deploy.timer`.

## Future option: GitHub Actions SSH deploy

A future CI option is a GitHub Actions workflow that connects over SSH (key stored in GitHub Actions secrets) and runs the same `deploy/auto-deploy.sh` command on the VPS. This keeps deploy logic in the repo script; the workflow only handles the SSH trigger. Not implemented in this repo.
