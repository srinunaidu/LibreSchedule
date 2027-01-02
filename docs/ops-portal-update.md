# OPS-1 Portal-triggered update (host updater)

Tier 1. Admin-only portal action triggers a **host-side** updater on the VPS. The app never gets Docker socket access and never runs upgrade commands.

## How it works
- App (`POST /api/v1/system/update/apply`) enqueues a tracked `system_update` job and calls the local updater over localhost with a shared bearer token.
- Host updater (`deploy/updater.py`, bound to `127.0.0.1` only) runs:
  1. `git -C <REPO_DIR> pull --ff-only`
  2. configured compose command (default `docker compose up -d --build`)
  3. health check URL
- Status: `GET /api/v1/system/update/apply/latest` (job) and updater `/status`. Release notes are fetched server-side by the app for the confirm dialog (no exec).

## VPS one-time setup
1. Create env file (root-only):
   ```bash
   sudo mkdir -p /etc/libreschedule
   sudo cp /opt/libreschedule/deploy/updater.env.example /etc/libreschedule/updater.env
   sudo chown root:root /etc/libreschedule/updater.env
   sudo chmod 600 /etc/libreschedule/updater.env
   sudoedit /etc/libreschedule/updater.env   # set UPDATE_TOKEN, REPO_DIR, COMPOSE_CMD, HEALTHCHECK_URL
   ```
2. Install and start systemd unit:
   ```bash
   sudo cp /opt/libreschedule/deploy/updater.service /etc/systemd/system/libreschedule-updater.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now libreschedule-updater
   sudo systemctl status libreschedule-updater
   ```
3. Configure the app (env / compose), then restart app:
   ```env
   UPDATE_APPLY_ENABLED=true
   UPDATER_URL=http://127.0.0.1:9123
   UPDATER_TOKEN=<same token as UPDATE_TOKEN>
   UPDATE_APPLY_TIMEOUT_SECONDS=300
   ```
   `deploy/docker-compose.yml` passes these variables to the API and worker containers and adds `host.docker.internal:host-gateway`. The worker container executes the update job, so it needs the same access as the API.
   - **Host-network app:** use `UPDATER_URL=http://127.0.0.1:9123` and keep `UPDATER_BIND=127.0.0.1`.
   - **Docker bridge app (default compose):** set `UPDATER_BIND=172.17.0.1` in `/etc/libreschedule/updater.env`, restrict port 9123 in the host firewall to the Docker network subnet (`sudo ufw allow from 172.18.0.0/16 to any port 9123 proto tcp` — verify your compose subnet), restart the updater, and set `UPDATER_URL=http://host.docker.internal:9123` in the app env. Never bind the updater to `0.0.0.0` or expose port 9123 publicly.

## Token rotation (manual)
1. Generate a new random token.
2. Update `UPDATE_TOKEN` in `/etc/libreschedule/updater.env` and restart updater.
3. Update `UPDATER_TOKEN` in the app env and restart app.
4. Confirm with a status check / dry run in a maintenance window.

## Safety / boundaries
- Updater binds loopback (or an explicit private Docker host-gateway address) only and requires bearer token (constant-time compare).
- No Docker socket mounted into the app container.
- Concurrent runs are rejected (409 / conflict).
- No secrets are returned by API, stored in job results, or written to audit payloads.
- On failure the updater reports failed and preserves host logs.

## Manual rollback
Portal update does **not** auto-rollback (owner decision). On failure:
```bash
# inspect updater logs
sudo journalctl -u libreschedule-updater -n 200 --no-pager
sudo tail -n 200 /var/log/libreschedule-updater.log

# rollback to a known-good commit/tag (example)
cd /opt/libreschedule
git reflog -n 10
git checkout <known-good-sha-or-tag>
docker compose -f docker-compose.yml up -d --build
```
Then verify `/api/v1/healthz` and the System Status page.
