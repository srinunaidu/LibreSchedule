#!/usr/bin/env python3
"""Idempotent Cloudflare edge setup for LibreSchedule.

Manages, using only the Python standard library:
  * two Cloudflare Tunnels (libreschedule-prod, libreschedule-qa)
  * their ingress configurations (app.<zone> -> localhost:8080,
    qa.<zone> -> localhost:8081 by default)
  * proxied CNAME records pointing at the tunnels
  * a Cloudflare Access application for qa.<zone> only (email OTP allow-list
    for the owner email)

Never deletes anything. The API token is read from CLOUDFLARE_API_TOKEN and is
never written to disk or printed. Tunnel tokens are written only to
tools/cloudflare/.state.json (mode 600, gitignored).
"""

import argparse
import datetime
import email.utils
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_BASE = "https://api.cloudflare.com/client/v4"
USER_AGENT = "LibreSchedule-cloudflare-setup/1.0"
TOKEN_ENV = "CLOUDFLARE_API_TOKEN"
SCRIPT_DIR = Path(__file__).resolve().parent
STATE_PATH = SCRIPT_DIR / ".state.json"
MAX_RETRIES = 5
BACKOFF_SECONDS = (0.5, 1.0, 2.0, 4.0, 8.0)
MAX_RETRY_AFTER = 120.0
OWNER_EMAIL = "srinu1354@gmail.com"
ACCESS_APP_NAME = "LibreSchedule QA"
ACCESS_POLICY_NAME = "Owner and maintainers"
ACCESS_ORG_NAME = "LibreSchedule"

ENVIRONMENTS = (
    {
        "key": "prod",
        "tunnel_name": "libreschedule-prod",
        "subdomain": "app",
        "origin": "http://localhost:8080",
        "dns_comment": "LibreSchedule prod tunnel (managed by tools/cloudflare/setup.py)",
    },
    {
        "key": "qa",
        "tunnel_name": "libreschedule-qa",
        "subdomain": "qa",
        "origin": "http://localhost:8081",
        "dns_comment": "LibreSchedule qa tunnel (managed by tools/cloudflare/setup.py)",
    },
)

STEP_ORDER = (
    ("tunnels", "Tunnels"),
    ("tunnel_configs", "Tunnel configurations"),
    ("dns", "DNS records"),
    ("access", "Access (QA)"),
)
OUTCOME_ORDER = (
    "created",
    "would_create",
    "updated",
    "would_update",
    "existed",
    "unchanged",
    "skipped",
)
OUTCOME_LABELS = {
    "created": "created",
    "would_create": "would create",
    "updated": "updated",
    "would_update": "would update",
    "existed": "existed",
    "unchanged": "unchanged",
    "skipped": "skipped",
}


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace(
        "+00:00", "Z"
    )


def format_cf_errors(errors):
    parts = []
    for item in errors or []:
        if isinstance(item, dict):
            code = item.get("code")
            message = item.get("message")
            if code is not None and message:
                parts.append(f"[{code}] {message}")
            elif message:
                parts.append(str(message))
            elif code is not None:
                parts.append(f"[{code}]")
            else:
                parts.append(json.dumps(item, sort_keys=True))
        else:
            parts.append(str(item))
    return "; ".join(parts)


def redact_text(text, token):
    if text is None:
        return text
    text = str(text)
    if token:
        text = text.replace(token, "[REDACTED]")
    return text


class CloudflareError(Exception):
    def __init__(self, method, path, status, errors=None, message=None):
        self.method = method
        self.path = path
        self.status = status
        self.errors = errors or []
        self.message = message
        parts = []
        parts.append(f"HTTP {status}" if status else "network error")
        parts.append(f"{method} {path}")
        if self.errors:
            parts.append(format_cf_errors(self.errors))
        if message:
            parts.append(str(message))
        super().__init__(" | ".join(parts))

    def with_redaction(self, api):
        self.errors = [
            {
                "code": item.get("code"),
                "message": api.redact(item.get("message")),
            }
            if isinstance(item, dict)
            else api.redact(item)
            for item in self.errors
        ]
        if self.message is not None:
            self.message = api.redact(self.message)
        self.path = api.redact(self.path)
        parts = [f"HTTP {self.status}" if self.status else "network error", f"{self.method} {self.path}"]
        if self.errors:
            parts.append(format_cf_errors(self.errors))
        if self.message:
            parts.append(str(self.message))
        self.args = (" | ".join(parts),)
        return self


def parse_retry_after(value):
    if value is None:
        return None
    value = str(value).strip()
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        parsed = email.utils.parsedate_to_datetime(value)
        if parsed is None:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=datetime.timezone.utc)
        delta = (parsed - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
        return max(0.0, delta)
    except (TypeError, ValueError, OverflowError):
        return None


class CloudflareAPI:
    """Minimal Cloudflare API v4 client with retries and token redaction."""

    def __init__(
        self,
        token,
        dry_run=False,
        transport=None,
        sleep_fn=time.sleep,
        base_url=API_BASE,
        timeout=30,
        err=None,
    ):
        self._token = token
        self.dry_run = bool(dry_run)
        self._transport = transport or self._default_transport
        self._sleep = sleep_fn
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._err = err or sys.stderr
        self._secrets = {token} if token else set()

    # -- secret handling -------------------------------------------------
    def add_secret(self, secret):
        if secret:
            self._secrets.add(secret)

    def redact(self, text):
        if text is None:
            return text
        text = str(text)
        for secret in sorted(self._secrets, key=len, reverse=True):
            if secret:
                text = text.replace(secret, "[REDACTED]")
        return text

    # -- transport -------------------------------------------------------
    def _default_transport(self, method, url, headers, data):
        req = urllib.request.Request(url, data=data, method=method)
        for key, value in headers.items():
            req.add_header(key, value)
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                return resp.status, dict(resp.headers.items()), resp.read()
        except urllib.error.HTTPError as exc:
            raw = b""
            try:
                raw = exc.read()
            except Exception:
                raw = b""
            hdrs = dict(exc.headers.items()) if exc.headers else {}
            return exc.code, hdrs, raw

    def _headers(self):
        return {
            "Authorization": "Bearer " + self._token,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }

    def request(self, method, path, query=None, payload=None, allow_404=False):
        if self.dry_run and method != "GET":
            raise RuntimeError(f"internal error: attempted {method} during dry run")

        url = self._base_url + path
        display_path = path
        if query:
            encoded = urllib.parse.urlencode(query)
            url += "?" + encoded
            display_path += "?" + encoded

        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")

        attempts = 0
        while True:
            try:
                status, headers, raw = self._transport(
                    method, url, self._headers(), data
                )
            except CloudflareError as exc:
                raise exc.with_redaction(self)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                reason = getattr(exc, "reason", None) or str(exc)
                raise CloudflareError(
                    method, display_path, 0, message=f"network error: {self.redact(reason)}"
                )

            lower_headers = {str(k).lower(): v for k, v in (headers or {}).items()}

            if status == 429 or 500 <= status < 600:
                if attempts < MAX_RETRIES:
                    delay = parse_retry_after(lower_headers.get("retry-after"))
                    if delay is None:
                        delay = BACKOFF_SECONDS[min(attempts, len(BACKOFF_SECONDS) - 1)]
                    delay = min(delay, MAX_RETRY_AFTER)
                    attempts += 1
                    print(
                        f"[retry] HTTP {status} on {method} {self.redact(display_path)}; "
                        f"sleeping {delay:.2f}s (retry {attempts}/{MAX_RETRIES})",
                        file=self._err,
                    )
                    self._sleep(delay)
                    continue

            body = {}
            raw_text = ""
            if raw:
                try:
                    raw_text = raw.decode("utf-8", errors="replace")
                except Exception:
                    raw_text = ""
                try:
                    parsed = json.loads(raw_text) if raw_text else {}
                    if isinstance(parsed, dict):
                        body = parsed
                    else:
                        body = {"result": parsed}
                except ValueError:
                    body = {}

            if status == 404 and allow_404:
                return None

            if 200 <= status < 300:
                if not raw_text:
                    return {"success": True, "result": None}
                if not body and raw_text:
                    raise CloudflareError(
                        method,
                        display_path,
                        status,
                        message=f"invalid JSON response: {self.redact(raw_text[:200])}",
                    )
                if body.get("success") is False:
                    raise CloudflareError(
                        method,
                        display_path,
                        status,
                        errors=body.get("errors") or [],
                        message=self.redact(body.get("message") or ""),
                    ).with_redaction(self)
                return body

            errors = body.get("errors") if isinstance(body, dict) else None
            message = None
            if not errors:
                snippet = self.redact(raw_text[:300]) if raw_text else ""
                message = f"unexpected HTTP {status}" + (f": {snippet}" if snippet else "")
            raise CloudflareError(
                method,
                display_path,
                status,
                errors=errors or [],
                message=self.redact(message) if message else None,
            ).with_redaction(self)

    def get(self, path, query=None, allow_404=False):
        return self.request("GET", path, query=query, allow_404=allow_404)

    def post(self, path, payload=None):
        return self.request("POST", path, payload=payload)

    def put(self, path, payload=None):
        return self.request("PUT", path, payload=payload)


def paginate(api, path, query=None, per_page=50):
    items = []
    page = 1
    while page <= 1000:
        params = dict(query or {})
        params["page"] = page
        params["per_page"] = per_page
        envelope = api.get(path, params)
        if envelope is None:
            break
        result = envelope.get("result")
        if not isinstance(result, list) or not result:
            break
        items.extend(result)
        info = envelope.get("result_info") or {}
        total_pages = info.get("total_pages")
        if isinstance(total_pages, int):
            if page >= total_pages:
                break
        elif len(result) < per_page:
            break
        page += 1
    return items


class Stats:
    def __init__(self):
        self.data = {}

    def add(self, step, outcome, count=1):
        bucket = self.data.setdefault(step, {})
        bucket[outcome] = bucket.get(outcome, 0) + count

    def as_dict(self):
        return {
            step: {outcome: self.data[step][outcome] for outcome in OUTCOME_ORDER if outcome in self.data.get(step, {})}
            for step, _ in STEP_ORDER
            if step in self.data
        }


def load_previous_state(path):
    try:
        raw = Path(path).read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(path, state):
    path = Path(path)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.chmod(path, 0o600)


def extract_token(envelope):
    if not isinstance(envelope, dict):
        return None
    result = envelope.get("result")
    if isinstance(result, str):
        return result or None
    if isinstance(result, dict):
        value = result.get("token")
        if isinstance(value, str) and value:
            return value
    return None


def normalize_domain(value):
    if not value:
        return ""
    value = str(value).strip().lower()
    if "://" in value:
        value = value.split("://", 1)[1]
    value = value.rstrip("/")
    return value


def app_matches_hostname(app, hostname):
    wanted = normalize_domain(hostname)
    if normalize_domain(app.get("domain")) == wanted:
        return True
    for dest in app.get("destinations") or []:
        if isinstance(dest, dict) and dest.get("type", "public") == "public":
            if normalize_domain(dest.get("uri")) == wanted:
                return True
    return False


def config_matches(current, desired_ingress):
    if not isinstance(current, dict):
        return False
    return current.get("ingress") == desired_ingress


def dns_record_matches(record, desired):
    return (
        str(record.get("type") or "").upper() == desired["type"]
        and str(record.get("content") or "").lower() == desired["content"].lower()
        and bool(record.get("proxied")) is True
        and str(record.get("ttl")) == str(desired["ttl"])
        and str(record.get("comment") or "") == desired["comment"]
    )


def resolve_account(api, accounts, override_id):
    if override_id:
        match = next((a for a in accounts if str(a.get("id")) == str(override_id)), None)
        if match:
            return match
        return {"id": override_id, "name": "(name not listed)"}
    if not accounts:
        return None
    if len(accounts) == 1:
        return accounts[0]
    matches = [a for a in accounts if "libreschedule" in str(a.get("name") or "").lower()]
    if len(matches) == 1:
        return matches[0]
    return accounts[0]


def resolve_zone(zones, override_name):
    if override_name:
        match = next(
            (z for z in zones if str(z.get("name") or "").lower() == override_name.lower()),
            None,
        )
        return match, ("override_missing" if match is None else None)
    if not zones:
        return None, "none"
    if len(zones) == 1:
        return zones[0], None
    matches = [z for z in zones if "libreschedule" in str(z.get("name") or "").lower()]
    if len(matches) == 1:
        return matches[0], None
    return None, "ambiguous"


def create_access_app(api, account_id, hostname):
    """Create the QA Access app. Returns (app_id, error)."""
    inline_policy = {
        "name": ACCESS_POLICY_NAME,
        "decision": "allow",
        "include": [{"email": {"email": OWNER_EMAIL}}],
    }
    base = {
        "name": ACCESS_APP_NAME,
        "domain": hostname,
        "type": "self_hosted",
        "session_duration": "24h",
    }
    apps_path = f"/accounts/{account_id}/access/apps"
    policies_path = f"/accounts/{account_id}/access/policies"
    last_error = None

    def extract_app_id(envelope):
        result = (envelope or {}).get("result")
        if isinstance(result, dict):
            return result.get("id")
        return None

    # Attempt 1: inline policies, exactly as designed.
    try:
        envelope = api.post(apps_path, {**base, "policies": [inline_policy]})
        return extract_app_id(envelope), None
    except CloudflareError as exc:
        last_error = exc
        if exc.status in (401, 403):
            return None, exc

    # Attempt 2: inline policies with explicit precedence.
    try:
        inline_with_precedence = {**inline_policy, "precedence": 1}
        envelope = api.post(apps_path, {**base, "policies": [inline_with_precedence]})
        return extract_app_id(envelope), None
    except CloudflareError as exc:
        last_error = exc
        if exc.status in (401, 403):
            return None, exc

    # Attempt 3: reusable policy, then attach by id.
    policy_id = None
    policy_variants = [
        inline_policy,
        {**inline_policy, "precedence": 1},
    ]
    for policy_payload in policy_variants:
        try:
            envelope = api.post(policies_path, policy_payload)
            result = (envelope or {}).get("result")
            if isinstance(result, dict) and result.get("id"):
                policy_id = result.get("id")
                break
        except CloudflareError as exc:
            last_error = exc
            if exc.status in (401, 403):
                return None, exc

    if policy_id:
        app_variants = [
            {**base, "policies": [{"id": policy_id}]},
            {
                **base,
                "destinations": [{"type": "public", "uri": hostname}],
                "policies": [{"id": policy_id}],
            },
        ]
        for app_payload in app_variants:
            try:
                envelope = api.post(apps_path, app_payload)
                return extract_app_id(envelope), None
            except CloudflareError as exc:
                last_error = exc
                if exc.status in (401, 403):
                    return None, exc

    return None, last_error


def run(
    args,
    token,
    *,
    transport=None,
    state_path=STATE_PATH,
    sleep_fn=time.sleep,
    out=None,
    err=None,
):
    out = out or sys.stdout
    err = err or sys.stderr

    def say(message=""):
        print(message, file=out)

    def complain(message):
        print(message, file=err)

    dry_run = bool(args.dry_run)
    started_at = utc_now()

    api = CloudflareAPI(
        token, dry_run=dry_run, transport=transport, sleep_fn=sleep_fn, err=err
    )

    # -- Step 1: verify token -------------------------------------------
    try:
        verify_envelope = api.get("/user/tokens/verify")
    except CloudflareError as exc:
        complain(f"ERROR: token verification failed: {exc}")
        complain("Result: BLOCKED (token invalid or not permitted to verify)")
        return 1
    verify_result = (verify_envelope or {}).get("result") or {}
    token_status = verify_result.get("status") or "unknown"
    say(f"Token verify: {token_status}")
    if token_status != "active":
        complain(f"ERROR: token is not active (status: {token_status}).")
        complain("Result: BLOCKED (token inactive)")
        return 1

    # -- Step 2: discover account / zone --------------------------------
    accounts = []
    accounts_error = None
    try:
        accounts = paginate(api, "/accounts")
    except CloudflareError as exc:
        accounts_error = exc

    if args.account_id:
        account = resolve_account(api, accounts, args.account_id)
        if accounts_error is not None:
            complain(
                f"WARNING: could not list accounts ({accounts_error}); using --account-id override."
            )
    else:
        if accounts_error is not None:
            complain(f"ERROR: cannot list accounts: {accounts_error}")
            complain(
                "Hint: the token needs Account:Read (Account Settings: Read) to list accounts, "
                "or pass --account-id."
            )
            complain("Result: BLOCKED (cannot list accounts)")
            return 1
        account = resolve_account(api, accounts, None)
        if account is None:
            complain("ERROR: this token can see no Cloudflare accounts.")
            complain("Result: BLOCKED (no accounts visible)")
            return 1
        if len(accounts) > 1:
            say(f"Accounts visible: {len(accounts)}")
            for item in accounts:
                marker = " <- using" if item is account else ""
                say(f"  - {item.get('name')} (id {item.get('id')}){marker}")
            if "libreschedule" not in str(account.get("name") or "").lower():
                complain(
                    "WARNING: multiple accounts and none is named like 'LibreSchedule'; "
                    "using the first. Pass --account-id to choose another."
                )

    account_id = str(account.get("id"))
    account_name = str(account.get("name") or "(unknown)")
    say(f"Account: {account_name} (id {account_id})")

    zones = []
    try:
        zones = paginate(api, "/zones")
    except CloudflareError as exc:
        complain(f"ERROR: cannot list zones: {exc}")
        complain(
            "Hint: the token needs Zone:Read on the account to discover zones "
            "(or add Zone:Read to the API token) and re-run."
        )
        complain("Result: BLOCKED (cannot list zones)")
        return 1

    zone, zone_problem = resolve_zone(zones, args.zone_name)

    if zone_problem == "ambiguous":
        complain(
            "ERROR: multiple zones are visible and none uniquely matches "
            "'libreschedule'. Pass --zone-name to choose one."
        )
        for item in zones:
            complain(
                f"  - {item.get('name')} (status {item.get('status')}, id {item.get('id')})"
            )
        complain("Result: STOPPED (zone ambiguous)")
        return 2
    if zone_problem == "override_missing":
        complain(f"ERROR: zone {args.zone_name!r} was not found in account {account_id}.")
        if zones:
            complain("Zones visible:")
            for item in zones:
                complain(
                    f"  - {item.get('name')} (status {item.get('status')}, id {item.get('id')})"
                )
        else:
            complain("No zones are visible in this account.")
        complain("Result: STOPPED (requested zone not found)")
        return 2
    if zone_problem == "none" and args.zone_name:
        complain(f"ERROR: no zone named {args.zone_name!r} exists in account {account_id}.")
        complain("Result: STOPPED (requested zone not found)")
        return 2

    zone_id = str(zone.get("id")) if zone else None
    zone_name = str(zone.get("name")) if zone else None
    zone_status = str(zone.get("status")) if zone else None
    zone_nameservers = list(zone.get("name_servers") or []) if zone else []

    if zone:
        say(
            f"Zone: {zone_name} (id {zone_id}) — status: {zone_status}; "
            f"nameservers: {', '.join(zone_nameservers) if zone_nameservers else '(none reported)'}"
        )
    else:
        say("Zone: none found in this account (NEEDS ZONE)")

    previous_state = load_previous_state(state_path)
    prev_tunnels = previous_state.get("tunnels") if isinstance(previous_state.get("tunnels"), dict) else {}
    prev_tokens = (
        previous_state.get("tunnel_tokens")
        if isinstance(previous_state.get("tunnel_tokens"), dict)
        else {}
    )

    stats = Stats()
    warnings = []
    failures = []
    manual_steps = []

    def add_warning(message):
        text = api.redact(message)
        warnings.append(text)
        complain(f"WARNING: {text}")

    def add_failure(message):
        text = api.redact(message)
        failures.append(text)
        complain(f"ERROR: {text}")

    tunnel_state = {}
    tunnel_tokens = {}
    tunnel_ids = {}
    access_app_id = None

    # -- Step 3a: tunnels ------------------------------------------------
    existing_tunnels = None
    try:
        existing_tunnels = paginate(
            api,
            f"/accounts/{account_id}/cfd_tunnel",
            {"is_deleted": "false"},
            per_page=100,
        )
    except CloudflareError as exc:
        add_failure(
            f"tunnels: cannot list tunnels: {exc} "
            "(needs Account: Cloudflare Tunnel: Edit)"
        )
        stats.add("tunnels", "skipped", len(ENVIRONMENTS))

    for env in ENVIRONMENTS:
        key = env["key"]
        name = env["tunnel_name"]
        hostname = f"{env['subdomain']}.{zone_name}" if zone_name else None
        tunnel_ids[key] = None
        tunnel_state[key] = {
            "id": None,
            "name": name,
            "hostname": hostname,
            "origin": env["origin"],
        }
        if existing_tunnels is None:
            continue

        matches = [
            t
            for t in existing_tunnels
            if t.get("name") == name and not t.get("deleted_at") and not t.get("is_deleted")
        ]
        if len(matches) > 1:
            add_warning(
                f"tunnels: found {len(matches)} live tunnels named {name}; reusing the first "
                f"({matches[0].get('id')})."
            )
        existing = matches[0] if matches else None

        if existing is None:
            if dry_run:
                stats.add("tunnels", "would_create")
                say(f"  [dry-run] tunnel {name}: would create")
                continue
            try:
                envelope = api.post(
                    f"/accounts/{account_id}/cfd_tunnel",
                    {"name": name, "config_src": "cloudflare"},
                )
                result = (envelope or {}).get("result") or {}
                tunnel_id = result.get("id")
                if not tunnel_id:
                    raise CloudflareError(
                        "POST",
                        f"/accounts/{account_id}/cfd_tunnel",
                        200,
                        message="create response did not contain a tunnel id",
                    )
                token_value = result.get("token") if isinstance(result.get("token"), str) else None
                if not token_value:
                    token_envelope = api.get(
                        f"/accounts/{account_id}/cfd_tunnel/{tunnel_id}/token"
                    )
                    token_value = extract_token(token_envelope)
                if token_value:
                    api.add_secret(token_value)
                    tunnel_tokens[key] = token_value
                else:
                    add_warning(f"tunnels: created {name} but no tunnel token was returned.")
                tunnel_ids[key] = tunnel_id
                tunnel_state[key]["id"] = tunnel_id
                stats.add("tunnels", "created")
                say(f"  tunnel {name}: created (id {tunnel_id})")
            except CloudflareError as exc:
                add_failure(
                    f"tunnels[{key}]: create failed: {exc} "
                    "(needs Account: Cloudflare Tunnel: Edit)"
                )
                stats.add("tunnels", "skipped")
        else:
            tunnel_id = existing.get("id")
            tunnel_ids[key] = tunnel_id
            tunnel_state[key]["id"] = tunnel_id
            stats.add("tunnels", "existed")
            say(f"  tunnel {name}: existed (id {tunnel_id})")
            if not dry_run:
                token_value = None
                try:
                    token_envelope = api.get(
                        f"/accounts/{account_id}/cfd_tunnel/{tunnel_id}/token"
                    )
                    token_value = extract_token(token_envelope)
                except CloudflareError as exc:
                    add_warning(f"tunnels[{key}]: could not read tunnel token: {exc}")
                if not token_value:
                    prev_tunnel = prev_tunnels.get(key) if isinstance(prev_tunnels.get(key), dict) else {}
                    prev_token = prev_tokens.get(key) or prev_tunnel.get("token")
                    if prev_tunnel.get("id") == tunnel_id and isinstance(prev_token, str) and prev_token:
                        token_value = prev_token
                if token_value:
                    api.add_secret(token_value)
                    tunnel_tokens[key] = token_value
                else:
                    add_warning(
                        f"tunnels[{key}]: no tunnel token available for existing tunnel {tunnel_id}; "
                        "run `cloudflared tunnel token <name>` or fetch it from the dashboard."
                    )

    # -- Step 3b: tunnel configurations ---------------------------------
    if zone is None:
        stats.add("tunnel_configs", "skipped", len(ENVIRONMENTS))
        say("  tunnel configurations: skipped (no zone found; hostnames unknown)")
    else:
        for env in ENVIRONMENTS:
            key = env["key"]
            tunnel_id = tunnel_ids.get(key)
            hostname = f"{env['subdomain']}.{zone_name}"
            if not tunnel_id:
                stats.add("tunnel_configs", "skipped")
                if dry_run:
                    say(
                        f"  [dry-run] tunnel configuration {env['tunnel_name']}: skipped "
                        "(tunnel does not exist yet; would be configured after creation)"
                    )
                continue
            desired_ingress = [
                {"hostname": hostname, "service": env["origin"]},
                {"service": "http_status:404"},
            ]
            path = f"/accounts/{account_id}/cfd_tunnel/{tunnel_id}/configurations"
            try:
                current_envelope = api.get(path, allow_404=True)
                current_result = (current_envelope or {}).get("result")
                current_config = (
                    current_result.get("config") if isinstance(current_result, dict) else None
                ) or {}
                if config_matches(current_config, desired_ingress):
                    stats.add("tunnel_configs", "unchanged")
                    say(f"  tunnel configuration {env['tunnel_name']}: unchanged")
                elif dry_run:
                    stats.add("tunnel_configs", "would_update")
                    say(f"  [dry-run] tunnel configuration {env['tunnel_name']}: would update")
                else:
                    api.put(path, {"config": {"ingress": desired_ingress}})
                    stats.add("tunnel_configs", "updated")
                    say(f"  tunnel configuration {env['tunnel_name']}: updated")
            except CloudflareError as exc:
                add_failure(f"tunnel_configs[{key}]: {exc}")
                stats.add("tunnel_configs", "skipped")

    # -- Step 3c: DNS ----------------------------------------------------
    if zone is None:
        stats.add("dns", "skipped", len(ENVIRONMENTS))
        say("  DNS records: skipped (no zone found)")
    elif zone_status != "active":
        stats.add("dns", "skipped", len(ENVIRONMENTS))
        say(
            f"  DNS records: skipped (zone status is {zone_status}; "
            "nameserver delegation pending)"
        )
    else:
        for env in ENVIRONMENTS:
            key = env["key"]
            tunnel_id = tunnel_ids.get(key)
            hostname = f"{env['subdomain']}.{zone_name}"
            if not tunnel_id:
                stats.add("dns", "skipped")
                continue
            desired = {
                "type": "CNAME",
                "name": env["subdomain"],
                "content": f"{tunnel_id}.cfargotunnel.com",
                "proxied": True,
                "ttl": 1,
                "comment": env["dns_comment"],
            }
            try:
                records = paginate(
                    api,
                    f"/zones/{zone_id}/dns_records",
                    {"name": hostname},
                    per_page=100,
                )
                matches = [
                    r
                    for r in records
                    if str(r.get("name") or "").lower() == hostname.lower()
                ]
                cname_matches = [
                    r for r in matches if str(r.get("type") or "").upper() == "CNAME"
                ]
                record = cname_matches[0] if cname_matches else (matches[0] if matches else None)

                if record is None:
                    if dry_run:
                        stats.add("dns", "would_create")
                        say(f"  [dry-run] DNS {hostname}: would create CNAME")
                    else:
                        api.post(f"/zones/{zone_id}/dns_records", desired)
                        stats.add("dns", "created")
                        say(f"  DNS {hostname}: created CNAME")
                    continue

                record_id = record.get("id")
                if dns_record_matches(record, desired):
                    stats.add("dns", "unchanged")
                    say(f"  DNS {hostname}: unchanged")
                elif dry_run:
                    stats.add("dns", "would_update")
                    say(f"  [dry-run] DNS {hostname}: would update (existing differs)")
                else:
                    api.put(f"/zones/{zone_id}/dns_records/{record_id}", desired)
                    stats.add("dns", "updated")
                    say(f"  DNS {hostname}: updated")
            except CloudflareError as exc:
                add_failure(
                    f"dns[{key}]: {exc} (needs Zone: DNS: Edit on {zone_name})"
                )
                stats.add("dns", "skipped")

    # -- Step 3d: Access (QA only) --------------------------------------
    if zone is None:
        stats.add("access", "skipped")
        say("  Access (QA): skipped (no zone found)")
    elif zone_status != "active":
        stats.add("access", "skipped")
        say(
            f"  Access (QA): skipped (zone status is {zone_status}; "
            "nameserver delegation pending)"
        )
    else:
        qa_hostname = f"qa.{zone_name}"
        org_path = f"/accounts/{account_id}/access/organizations"
        org_ready = False
        try:
            org_envelope = api.get(org_path, allow_404=True)
        except CloudflareError as exc:
            add_warning(
                f"access: cannot read Access organization: {exc} "
                "(needs Account: Access: Apps and Policies: Edit)"
            )
            org_envelope = None
            org_ready = False
        else:
            org_result = (org_envelope or {}).get("result") if org_envelope else None
            org_ready = isinstance(org_result, dict) and bool(org_result.get("id"))

        if not org_ready:
            if dry_run:
                stats.add("access", "skipped")
                say(
                    "  [dry-run] Access (QA): Access organization missing; "
                    "would attempt creation (normally a 1-click step in Zero Trust dashboard)"
                )
                manual_steps.append(
                    "Create the Cloudflare Access organization once in the Zero Trust dashboard "
                    "(team name/domain), then re-run to create the QA Access app."
                )
            else:
                org_created = False
                try:
                    org_envelope = api.post(org_path, {"name": ACCESS_ORG_NAME})
                    org_result = (org_envelope or {}).get("result") or {}
                    org_created = isinstance(org_result, dict) and bool(org_result.get("id"))
                    if org_created:
                        say("  Access organization: created")
                except CloudflareError as exc:
                    add_warning(f"access: could not create Access organization: {exc}")
                if org_created:
                    org_ready = True
                else:
                    stats.add("access", "skipped")
                    say("  Access (QA): skipped (Access organization missing)")
                    manual_steps.append(
                        "Create the Cloudflare Access organization once in the Zero Trust "
                        "dashboard (team name/domain), then re-run to create the QA Access app."
                    )

        if org_ready:
            try:
                apps = paginate(api, f"/accounts/{account_id}/access/apps")
            except CloudflareError as exc:
                add_warning(f"access: cannot list Access apps: {exc}")
                stats.add("access", "skipped")
                say("  Access (QA): skipped (cannot list Access apps)")
                manual_steps.append(
                    "Create the self-hosted Access app for qa.<zone> in the Zero Trust dashboard "
                    f"(policy: allow {OWNER_EMAIL}), then re-run."
                )
                apps = None

            if apps is not None:
                existing_app = next((a for a in apps if app_matches_hostname(a, qa_hostname)), None)
                if existing_app is not None:
                    access_app_id = existing_app.get("id")
                    stats.add("access", "existed")
                    say(
                        f"  Access (QA): existed for {qa_hostname} (app id {access_app_id})"
                    )
                elif dry_run:
                    stats.add("access", "would_create")
                    say(f"  [dry-run] Access (QA): would create app for {qa_hostname}")
                else:
                    app_id, app_error = create_access_app(api, account_id, qa_hostname)
                    if app_id:
                        access_app_id = app_id
                        stats.add("access", "created")
                        say(
                            f"  Access (QA): created app for {qa_hostname} (app id {app_id})"
                        )
                    else:
                        stats.add("access", "skipped")
                        say("  Access (QA): skipped (could not create app)")
                        add_warning(
                            f"access: could not create QA Access app"
                            + (f": {app_error}" if app_error else "")
                        )
                        manual_steps.append(
                            "Create the self-hosted Access app for qa.<zone> in the Zero Trust "
                            f"dashboard (policy: allow {OWNER_EMAIL}), then re-run."
                        )

    # -- Manual follow-ups ----------------------------------------------
    if zone is None:
        manual_steps.append(
            "Add a domain/zone to Cloudflare and delegate its nameservers to Cloudflare "
            "(or use a free subdomain with NS delegation such as is-a.dev), then re-run "
            "this script (optionally with --zone-name)."
        )
    elif zone_status != "active":
        manual_steps.append(
            f"Delegate {zone_name} to Cloudflare nameservers at the registrar: "
            f"{', '.join(zone_nameservers) if zone_nameservers else '(see Cloudflare dashboard)'}. "
            "Wait until zone status is active, then re-run this script."
        )

    # -- State -----------------------------------------------------------
    finished_at = utc_now()
    state = {
        "version": 1,
        "started_at": started_at,
        "finished_at": finished_at,
        "updated_at": finished_at,
        "account_id": account_id,
        "account_name": account_name,
        "zone_id": zone_id,
        "zone_name": zone_name,
        "zone_status": zone_status,
        "zone_name_servers": zone_nameservers,
        "tunnels": tunnel_state,
        "tunnel_tokens": tunnel_tokens,
        "access_app_id": access_app_id,
        "counts": stats.as_dict(),
        "warnings": warnings,
        "failures": failures,
        "manual_steps": manual_steps,
    }

    if not dry_run:
        write_state(state_path, state)

    # -- Summary ---------------------------------------------------------
    result = None
    if failures:
        result = "BLOCKED"
    elif zone is None:
        result = "NEEDS ZONE"
    elif zone_status != "active":
        result = "NEEDS ZONE DELEGATION"
    elif manual_steps:
        result = "READY (manual follow-ups pending)"
    else:
        result = "READY"

    say()
    say("=== Summary ===")
    if dry_run:
        say("Mode: DRY RUN (GET only; no changes made, no state written)")
    else:
        say("Mode: APPLY")
    say(f"Account: {account_name} (id {account_id})")
    if zone:
        say(
            f"Zone: {zone_name} — status: {zone_status}; nameservers: "
            f"{', '.join(zone_nameservers) if zone_nameservers else '(none reported)'}"
        )
    else:
        say("Zone: none found")
    for step, label in STEP_ORDER:
        bucket = stats.data.get(step)
        if not bucket:
            continue
        pieces = [
            f"{bucket[outcome]} {OUTCOME_LABELS[outcome]}"
            for outcome in OUTCOME_ORDER
            if bucket.get(outcome)
        ]
        say(f"  {label}: {', '.join(pieces)}")
    if access_app_id:
        say(f"  Access app id: {access_app_id}")
    say("Tunnel tokens: stored in state file only (not printed)")
    if dry_run:
        say("State file: (not written in dry-run)")
    else:
        say(f"State file: {state_path} (mode 600; contains secrets; gitignored)")
    if warnings:
        say(f"Warnings ({len(warnings)}):")
        for item in warnings:
            say(f"  - {item}")
    if failures:
        say(f"Failures ({len(failures)}):")
        for item in failures:
            say(f"  - {item}")
    if manual_steps:
        say(f"Manual follow-ups ({len(manual_steps)}):")
        for item in manual_steps:
            say(f"  - {item}")
    say(f"Result: {result}")

    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently configure LibreSchedule's Cloudflare edge (tunnels, tunnel "
            "configurations, DNS, and QA Access). Reads the API token from the "
            "CLOUDFLARE_API_TOKEN environment variable. Never deletes anything."
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="GET only: report what would change without modifying Cloudflare or writing state",
    )
    parser.add_argument(
        "--account-id",
        default=None,
        help="Cloudflare account id override (useful when the token sees several accounts)",
    )
    parser.add_argument(
        "--zone-name",
        default=None,
        help="Cloudflare zone name override (for example example.com)",
    )
    args = parser.parse_args(argv)

    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        print(
            f"ERROR: {TOKEN_ENV} environment variable is not set. Nothing was done.",
            file=sys.stderr,
        )
        return 1

    try:
        return run(args, token)
    except CloudflareError as exc:
        print(f"ERROR: {redact_text(str(exc), token)}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("ERROR: interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
