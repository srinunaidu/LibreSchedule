#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""LibreSchedule host updater (OPS-1, Tier 1).

Localhost-only HTTP helper that applies a safe update sequence on the VPS.
- Binds 127.0.0.1 only.
- Requires Authorization: Bearer <UPDATE_TOKEN> (from env).
- Runs: git -C REPO_DIR pull --ff-only, then COMPOSE_CMD (shell=false), then HEALTHCHECK_URL.
- Rejects concurrent runs. No secrets in responses/logs. No Docker socket exposed to app.

Env (see updater.env.example): UPDATE_TOKEN, REPO_DIR, COMPOSE_CMD, HEALTHCHECK_URL,
UPDATER_BIND (default 127.0.0.1), UPDATER_PORT (default 9123), UPDATE_TIMEOUT_S (default 600).
"""
from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

BIND = os.environ.get("UPDATER_BIND", "127.0.0.1")
PORT = int(os.environ.get("UPDATER_PORT", "9123"))
TOKEN = os.environ.get("UPDATE_TOKEN", "")
REPO_DIR = os.environ.get("REPO_DIR", "/opt/libreschedule")
# Command run after pull. Example: "docker compose -f docker-compose.yml up -d --build"
COMPOSE_CMD = os.environ.get("COMPOSE_CMD", "docker compose up -d --build")
HEALTHCHECK_URL = os.environ.get("HEALTHCHECK_URL", "http://127.0.0.1:8080/api/v1/healthz")
TIMEOUT_S = int(os.environ.get("UPDATE_TIMEOUT_S", "600"))
LOG_PATH = os.environ.get("UPDATER_LOG", "/var/log/libreschedule-updater.log")

_lock = threading.Lock()
_state: dict[str, object] = {
    "status": "idle",
    "run_id": None,
    "started_at": None,
    "finished_at": None,
    "error": None,
    "message": None,
    "current": None,
    "latest": None,
    "current_release": None,
    "latest_release": None,
}
_state_lock = threading.Lock()


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _log(msg: str) -> None:
    line = f"{_now()} {msg}\n"
    try:
        os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass
    print(line, end="", flush=True)


def _set_state(**kwargs: object) -> None:
    with _state_lock:
        _state.update(kwargs)


def _get_state() -> dict[str, object]:
    with _state_lock:
        return dict(_state)


def _run_cmd(args: list[str], *, cwd: str | None = None, timeout: int = 300) -> tuple[int, str]:
    proc = subprocess.run(  # noqa: S603
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    # Do not return secrets; keep a short tail for diagnostics.
    out = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
    tail = "\n".join(out.splitlines()[-20:])[-2000:]
    return proc.returncode, tail


def _git_value(*args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", REPO_DIR, *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return None
    value = (proc.stdout or "").strip()
    return value if proc.returncode == 0 and value else None


def _git_rev() -> str | None:
    return _git_value("rev-parse", "--short", "HEAD")


def _git_release() -> str | None:
    return _git_value("describe", "--tags", "--always")


def _healthcheck() -> tuple[bool, str]:
    try:
        req = Request(HEALTHCHECK_URL, headers={"User-Agent": "LibreSchedule-Updater"})
        with urlopen(req, timeout=15) as resp:  # noqa: S310 - operator-configured localhost URL
            ok = 200 <= resp.status < 300
            return ok, f"health_http_{resp.status}"
    except Exception as exc:
        return False, f"health_error:{type(exc).__name__}"


def _do_update(run_id: str) -> None:
    before_rev = _git_rev()
    before_release = _git_release()
    _set_state(
        status="running",
        run_id=run_id,
        started_at=_now(),
        finished_at=None,
        error=None,
        message="starting",
        current=before_rev,
        latest=None,
        current_release=before_release,
        latest_release=None,
    )
    _log(f"run={run_id} starting")
    try:
        # 1) git pull --ff-only
        _set_state(message="git_pull")
        rc, tail = _run_cmd(["git", "-C", REPO_DIR, "pull", "--ff-only"], timeout=min(TIMEOUT_S, 300))
        _log(f"run={run_id} git_pull rc={rc}")
        if rc != 0:
            _log(f"run={run_id} git_pull_failed tail={tail[-500:]}")
            _set_state(status="failed", finished_at=_now(), error="git_pull_failed", message="git pull --ff-only failed")
            return
        after_rev = _git_rev()
        after_release = _git_release()
        _set_state(latest=after_rev, latest_release=after_release)

        # 2) docker compose up -d --build (configured command, no shell)
        _set_state(message="compose_up")
        cmd = shlex.split(COMPOSE_CMD)
        if not cmd:
            _set_state(status="failed", finished_at=_now(), error="compose_cmd_invalid", message="invalid compose command")
            return
        rc, tail = _run_cmd(cmd, cwd=REPO_DIR, timeout=min(TIMEOUT_S, 900))
        _log(f"run={run_id} compose_up rc={rc}")
        if rc != 0:
            _log(f"run={run_id} compose_up_failed tail={tail[-500:]}")
            _set_state(status="failed", finished_at=_now(), error="compose_up_failed", message="docker compose up failed")
            return

        # 3) health check
        _set_state(message="health_check")
        ok, hmsg = _healthcheck()
        _log(f"run={run_id} health ok={ok} msg={hmsg}")
        if not ok:
            _set_state(status="failed", finished_at=_now(), error="health_check_failed", message=hmsg)
            return

        _set_state(status="succeeded", finished_at=_now(), error=None, message="succeeded")
        _log(f"run={run_id} succeeded")
    except subprocess.TimeoutExpired:
        _log(f"run={run_id} timeout")
        _set_state(status="failed", finished_at=_now(), error="update_timeout", message="timeout")
    except Exception as exc:
        _log(f"run={run_id} exception={type(exc).__name__}")
        _set_state(status="failed", finished_at=_now(), error="update_exception", message=type(exc).__name__)
    finally:
        try:
            _lock.release()
        except RuntimeError:
            pass


class Handler(BaseHTTPRequestHandler):
    server_version = "LibreScheduleUpdater/1"

    def _send(self, code: int, payload: dict[str, object]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _auth_ok(self) -> bool:
        if not TOKEN:
            return False
        auth = self.headers.get("Authorization", "")
        expected = f"Bearer {TOKEN}"
        # constant-time compare
        if len(auth) != len(expected):
            return False
        result = 0
        for a, b in zip(auth.encode("utf-8"), expected.encode("utf-8")):
            result |= a ^ b
        return result == 0

    def do_GET(self) -> None:  # noqa: N802
        if not self._auth_ok():
            self._send(401, {"status": "failed", "error": "unauthorized"})
            return
        if self.path == "/status":
            self._send(200, _get_state())
            return
        self._send(404, {"status": "failed", "error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._auth_ok():
            self._send(401, {"status": "failed", "error": "unauthorized"})
            return
        if self.path != "/update":
            self._send(404, {"status": "failed", "error": "not_found"})
            return
        if not _lock.acquire(blocking=False):
            self._send(409, {**_get_state(), "error": "update_already_running"})
            return
        run_id = str(int(time.time()))
        _set_state(
            status="running",
            run_id=run_id,
            started_at=_now(),
            finished_at=None,
            error=None,
            message="starting",
            latest=None,
            latest_release=None,
        )
        t = threading.Thread(target=_do_update, args=(run_id,), daemon=True)
        t.start()
        self._send(202, _get_state())

    def log_message(self, fmt: str, *args: object) -> None:  # noqa: A003
        # Avoid default stderr access logs with tokens/paths noise; keep minimal.
        _log("http " + (fmt % args))


def main() -> None:
    import ipaddress

    bind_ok = BIND in {"127.0.0.1", "localhost", "::1"}
    if not bind_ok:
        try:
            addr = ipaddress.ip_address(BIND)
            # Allow an explicit Docker host-gateway/private address; never 0.0.0.0.
            bind_ok = bool(addr.is_private and not addr.is_unspecified and not addr.is_multicast)
        except ValueError:
            bind_ok = False
    if not bind_ok:
        raise SystemExit("UPDATER_BIND must be loopback or an explicit private address")
    if not TOKEN:
        raise SystemExit("UPDATE_TOKEN is required")
    _set_state(current=_git_rev(), current_release=_git_release())
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    _log(f"listening bind={BIND} port={PORT} repo={REPO_DIR}")
    server.serve_forever()


if __name__ == "__main__":
    main()
