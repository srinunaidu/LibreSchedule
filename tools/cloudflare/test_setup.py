#!/usr/bin/env python3
"""Tests for tools/cloudflare/setup.py using a fake Cloudflare API transport.

Run from the repo root:
    python3 -m unittest discover -s tools/cloudflare -p 'test_*.py' -v
"""

import argparse
import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import setup  # noqa: E402

API_BASE = "https://api.cloudflare.com/client/v4"
TOKEN = "test-api-token-SECRET-123"
ZONE = {
    "id": "zone-1",
    "name": "libreschedule.test",
    "status": "active",
    "name_servers": ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"],
}


def page_of(items, query):
    per_page = int(query.get("per_page", 50))
    page = int(query.get("page", 1))
    start = (page - 1) * per_page
    chunk = items[start : start + per_page]
    total_pages = max(1, (len(items) + per_page - 1) // per_page) if items else 0
    info = {
        "page": page,
        "per_page": per_page,
        "count": len(chunk),
        "total_count": len(items),
        "total_pages": total_pages,
    }
    return chunk, info


def ok(result, result_info=None):
    body = {"success": True, "errors": [], "messages": [], "result": result}
    if result_info is not None:
        body["result_info"] = result_info
    return body


def fail(code, message):
    return {"success": False, "errors": [{"code": code, "message": message}], "messages": [], "result": None}


class FakeCloudflare:
    """In-memory stand-in for the subset of the Cloudflare API used by setup.py."""

    def __init__(
        self,
        token=TOKEN,
        accounts=None,
        zones="default",
        access_org=True,
        allow_org_create=False,
        require_separate_policies=False,
        require_policy_precedence=False,
        token_status="active",
    ):
        self.token = token
        self.accounts = accounts if accounts is not None else [{"id": "acc-1", "name": "LibreSchedule"}]
        if zones == "default":
            zones = [dict(ZONE)]
        self.zones = zones
        self.token_status = token_status
        self.access_org = {"id": "org-1", "name": "LibreSchedule"} if access_org else None
        self.allow_org_create = allow_org_create
        self.require_separate_policies = require_separate_policies
        self.require_policy_precedence = require_policy_precedence
        self.tunnels = []
        self.configs = {}
        self.dns = {}
        self.access_apps = []
        self.access_policies = []
        self.calls = []
        self.sleeps = []
        self.injected = {}
        self._counter = 0

    def sleep(self, delay):
        self.sleeps.append(delay)

    def next_id(self, prefix):
        self._counter += 1
        return f"{prefix}-{self._counter}"

    def __call__(self, method, url, headers, data):
        assert url.startswith(API_BASE + "/"), url
        parsed = urllib.parse.urlsplit(url)
        path = parsed.path[len("/client/v4") :]
        query = {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        body = json.loads(data.decode("utf-8")) if data else None
        self.calls.append({"method": method, "path": path, "query": query, "body": body})

        if headers.get("Authorization") != "Bearer " + self.token:
            return self._reply(401, fail(10000, "Authentication error"))

        queued = self.injected.get((method, path))
        if queued:
            status, hdrs, payload = queued.pop(0)
            raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
            return status, dict(hdrs or {}), raw

        status, payload = self.route(method, path, query, body)
        return self._reply(status, payload)

    def _reply(self, status, payload, headers=None):
        raw = json.dumps(payload).encode("utf-8") if not isinstance(payload, bytes) else payload
        hdrs = {"Content-Type": "application/json"}
        hdrs.update(headers or {})
        return status, hdrs, raw

    def route(self, method, path, query, body):
        parts = [p for p in path.split("/") if p]
        body = body or {}

        if method == "GET" and path == "/user/tokens/verify":
            return 200, ok({"id": "token-1", "status": self.token_status})

        if method == "GET" and path == "/accounts":
            chunk, info = page_of(self.accounts, query)
            return 200, ok(chunk, info)

        if method == "GET" and path == "/zones":
            chunk, info = page_of(self.zones, query)
            return 200, ok(chunk, info)

        if len(parts) >= 3 and parts[0] == "accounts" and parts[2] == "cfd_tunnel":
            account_id = parts[1]
            if len(parts) == 3:
                if method == "GET":
                    active = [self._public_tunnel(t) for t in self.tunnels if not t.get("deleted_at")]
                    chunk, info = page_of(active, query)
                    return 200, ok(chunk, info)
                if method == "POST":
                    name = body.get("name")
                    tunnel = {
                        "id": self.next_id("tunnel"),
                        "name": name,
                        "token": f"tunnel-token-secret-{name}",
                        "account": account_id,
                        "config_src": body.get("config_src"),
                    }
                    self.tunnels.append(tunnel)
                    return 200, ok(dict(tunnel))
            if len(parts) == 4:
                tunnel = self.find_tunnel(parts[3])
                if tunnel is None:
                    return 404, fail(1003, "Tunnel not found")
                return 200, ok(self._public_tunnel(tunnel))
            if len(parts) >= 5 and parts[4] == "token" and method == "GET":
                tunnel = self.find_tunnel(parts[3])
                if tunnel is None:
                    return 404, fail(1003, "Tunnel not found")
                return 200, ok(tunnel["token"])
            if len(parts) == 5 and parts[4] == "configurations":
                tunnel = self.find_tunnel(parts[3])
                if tunnel is None:
                    return 404, fail(1003, "Tunnel not found")
                if method == "GET":
                    return 200, ok({"config": self.configs.get(parts[3], {})})
                if method == "PUT":
                    config = (body or {}).get("config") or {}
                    self.configs[parts[3]] = config
                    return 200, ok({"config": config})
            return 404, fail(7003, "Could not route request")

        if len(parts) >= 3 and parts[0] == "zones" and parts[2] == "dns_records":
            zone_id = parts[1]
            records = self.dns.setdefault(zone_id, [])
            if len(parts) == 3:
                if method == "GET":
                    wanted = query.get("name")
                    selected = [
                        r for r in records if not wanted or str(r.get("name")).lower() == wanted.lower()
                    ]
                    chunk, info = page_of(selected, query)
                    return 200, ok(chunk, info)
                if method == "POST":
                    record = dict(body)
                    record["name"] = self.qualify_dns_name(zone_id, record.get("name"))
                    record["id"] = self.next_id("dns")
                    records.append(record)
                    return 200, ok(record)
            if len(parts) == 4 and method == "PUT":
                for record in records:
                    if record["id"] == parts[3]:
                        update = dict(body)
                        update["name"] = self.qualify_dns_name(zone_id, update.get("name"))
                        record.update(update)
                        record["id"] = parts[3]
                        return 200, ok(record)
                return 404, fail(81044, "Record does not exist")
            return 404, fail(7003, "Could not route request")

        if len(parts) >= 4 and parts[0] == "accounts" and parts[2] == "access":
            resource = parts[3]
            if resource == "organizations" and len(parts) == 4:
                if method == "GET":
                    if self.access_org is None:
                        return 404, fail(12130, "Access organization not found")
                    return 200, ok(self.access_org)
                if method == "POST":
                    if not self.allow_org_create:
                        return 400, fail(12131, "auth_domains is required to create an Access organization")
                    self.access_org = {
                        "id": self.next_id("org"),
                        "name": body.get("name"),
                        "auth_domains": ["libreschedule.cloudflareaccess.com"],
                    }
                    return 200, ok(self.access_org)
            if resource == "apps" and len(parts) == 4:
                if method == "GET":
                    chunk, info = page_of(self.access_apps, query)
                    return 200, ok(chunk, info)
                if method == "POST":
                    if self.access_org is None:
                        return 400, fail(12130, "Access organization not found")
                    policies = body.get("policies") or []
                    if self.require_separate_policies and any("id" not in p for p in policies):
                        return 400, fail(12150, "policies must reference reusable policies by id")
                    if self.require_policy_precedence and any(
                        "id" not in p and "precedence" not in p for p in policies
                    ):
                        return 400, fail(12151, "policy precedence is required")
                    app = dict(body)
                    app["id"] = self.next_id("app")
                    self.access_apps.append(app)
                    return 200, ok(app)
            if resource == "policies" and len(parts) == 4 and method == "POST":
                if self.require_policy_precedence and "precedence" not in body:
                    return 400, fail(12152, "precedence is required")
                policy = dict(body)
                policy["id"] = self.next_id("pol")
                self.access_policies.append(policy)
                return 200, ok(policy)

        return 404, fail(7003, "Could not route request")

    def find_tunnel(self, tunnel_id):
        return next((t for t in self.tunnels if t["id"] == tunnel_id and not t.get("deleted_at")), None)

    def qualify_dns_name(self, zone_id, name):
        zone = next((z for z in self.zones if z.get("id") == zone_id), None)
        if not name or "." not in name or zone is None:
            if zone is not None and name:
                return f"{name}.{zone['name']}"
            return name
        return name

    def _public_tunnel(self, tunnel):
        return {k: v for k, v in tunnel.items() if k != "token"}

    def add_tunnel(self, name, tunnel_id=None, token=None):
        tunnel = {
            "id": tunnel_id or f"tid-{name}",
            "name": name,
            "token": token or f"tunnel-token-secret-{name}",
        }
        self.tunnels.append(tunnel)
        return tunnel

    def methods_used(self, include=None):
        return [
            c["method"]
            for c in self.calls
            if include is None or c["path"] in include
        ]


def make_args(dry_run=False, account_id=None, zone_name=None):
    return argparse.Namespace(dry_run=dry_run, account_id=account_id, zone_name=zone_name)


class CloudflareSetupTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.state_path = self.tmp / ".state.json"

    def tearDown(self):
        self._tmp.cleanup()

    def run_setup(self, fake, dry_run=False, account_id=None, zone_name=None, token=TOKEN):
        out, err = io.StringIO(), io.StringIO()
        code = setup.run(
            make_args(dry_run, account_id, zone_name),
            token,
            transport=fake,
            sleep_fn=fake.sleep,
            state_path=self.state_path,
            out=out,
            err=err,
        )
        return code, out.getvalue(), err.getvalue()

    def read_state(self):
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    # -- token / args ----------------------------------------------------
    def test_missing_env_var_exits_cleanly(self):
        err = io.StringIO()
        env = dict(os.environ)
        env.pop("CLOUDFLARE_API_TOKEN", None)
        with mock.patch.dict(os.environ, env, clear=True):
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = setup.main(["--dry-run"])
        self.assertEqual(code, 1)
        self.assertIn("CLOUDFLARE_API_TOKEN", err.getvalue())
        self.assertIn("Nothing was done", err.getvalue())

    def test_verify_failure_reports_cf_codes_and_scrubs_token(self):
        fake = FakeCloudflare()
        fake.injected[("GET", "/user/tokens/verify")] = [
            (
                401,
                {},
                fail(10000, f"Invalid API Token: {TOKEN}"),
            )
        ]
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertNotEqual(code, 0)
        self.assertIn("401", err)
        self.assertIn("[10000]", err)
        self.assertIn("Invalid API Token", err)
        self.assertIn("[REDACTED]", err)
        self.assertNotIn(TOKEN, out + err)
        self.assertNotIn(TOKEN, self.read_state_text())
        self.assertFalse(self.state_path.exists())
        self.assertIn("BLOCKED", out + err)
        self.assertEqual([c["path"] for c in fake.calls], ["/user/tokens/verify"])

    def test_inactive_token_is_blocked(self):
        fake = FakeCloudflare(token_status="disabled")
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 1)
        self.assertIn("Token verify: disabled", out)
        self.assertIn("BLOCKED", out + err)
        self.assertEqual(len(fake.calls), 1)

    def read_state_text(self):
        return self.state_path.read_text(encoding="utf-8") if self.state_path.exists() else ""

    # -- discovery -------------------------------------------------------
    def test_account_and_zone_preference_among_multiple(self):
        fake = FakeCloudflare(
            accounts=[{"id": "acc-personal", "name": "Personal"}, {"id": "acc-libre", "name": "LibreSchedule"}],
            zones=[
                {"id": "z-other", "name": "unrelated.test", "status": "active", "name_servers": []},
                {
                    "id": "z-libre",
                    "name": "libreschedule.test",
                    "status": "active",
                    "name_servers": ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"],
                },
            ],
        )
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 0, out + err)
        self.assertIn("Account: LibreSchedule (id acc-libre)", out)
        self.assertIn("Zone: libreschedule.test", out)
        tunnel_calls = [c for c in fake.calls if c["path"].endswith("/cfd_tunnel")]
        self.assertTrue(tunnel_calls)
        self.assertTrue(all(c["path"].startswith("/accounts/acc-libre/") for c in tunnel_calls))

    def test_ambiguous_zones_stop_and_ask_for_zone_name(self):
        fake = FakeCloudflare(
            zones=[
                {"id": "z1", "name": "one.test", "status": "active", "name_servers": []},
                {"id": "z2", "name": "two.test", "status": "active", "name_servers": []},
            ]
        )
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 2)
        self.assertIn("one.test", err)
        self.assertIn("two.test", err)
        self.assertIn("--zone-name", err)
        self.assertFalse(any("cfd_tunnel" in c["path"] for c in fake.calls))
        self.assertFalse(self.state_path.exists())

    def test_zone_name_override_and_account_id_override(self):
        fake = FakeCloudflare(
            accounts=[{"id": "acc-1", "name": "Personal"}, {"id": "acc-2", "name": "LibreSchedule"}],
            zones=[
                {"id": "z1", "name": "one.test", "status": "active", "name_servers": []},
                {"id": "z2", "name": "two.test", "status": "active", "name_servers": []},
            ],
        )
        code, out, err = self.run_setup(
            fake, dry_run=True, account_id="acc-1", zone_name="two.test"
        )
        self.assertEqual(code, 0, out + err)
        self.assertIn("Account: Personal (id acc-1)", out)
        self.assertIn("Zone: two.test", out)
        tunnel_calls = [c for c in fake.calls if c["path"].endswith("/cfd_tunnel")]
        self.assertTrue(tunnel_calls)
        self.assertTrue(all(c["path"].startswith("/accounts/acc-1/") for c in tunnel_calls))

    def test_unknown_zone_override_exits_nonzero(self):
        fake = FakeCloudflare()
        code, out, err = self.run_setup(fake, dry_run=True, zone_name="nope.test")
        self.assertEqual(code, 2)
        self.assertIn("nope.test", err)
        self.assertIn("libreschedule.test", err)

    # -- full apply + idempotency ---------------------------------------
    def test_apply_creates_everything_and_second_run_is_idempotent(self):
        fake = FakeCloudflare()
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(stat.S_IMODE(os.stat(self.state_path).st_mode), 0o600)

        self.assertEqual(state["account_id"], "acc-1")
        self.assertEqual(state["zone_id"], "zone-1")
        self.assertEqual(state["zone_name"], "libreschedule.test")
        self.assertEqual(state["zone_status"], "active")
        self.assertEqual(state["zone_name_servers"], ZONE["name_servers"])
        prod = state["tunnels"]["prod"]
        qa = state["tunnels"]["qa"]
        self.assertEqual(prod["name"], "libreschedule-prod")
        self.assertEqual(prod["hostname"], "app.libreschedule.test")
        self.assertEqual(prod["origin"], "http://localhost:8080")
        self.assertTrue(prod["id"])
        self.assertEqual(qa["name"], "libreschedule-qa")
        self.assertEqual(qa["hostname"], "qa.libreschedule.test")
        self.assertEqual(qa["origin"], "http://localhost:8081")
        self.assertTrue(qa["id"])
        self.assertEqual(state["tunnel_tokens"]["prod"], "tunnel-token-secret-libreschedule-prod")
        self.assertEqual(state["tunnel_tokens"]["qa"], "tunnel-token-secret-libreschedule-qa")
        self.assertEqual(state["counts"]["tunnels"], {"created": 2})
        self.assertEqual(state["counts"]["tunnel_configs"], {"updated": 2})
        self.assertEqual(state["counts"]["dns"], {"created": 2})
        self.assertEqual(state["counts"]["access"], {"created": 1})
        self.assertEqual(state["access_app_id"], fake.access_apps[0]["id"])
        self.assertEqual(state["manual_steps"], [])

        # Tunnel configurations.
        self.assertEqual(
            fake.configs[prod["id"]],
            {
                "ingress": [
                    {"hostname": "app.libreschedule.test", "service": "http://localhost:8080"},
                    {"service": "http_status:404"},
                ]
            },
        )
        self.assertEqual(
            fake.configs[qa["id"]],
            {
                "ingress": [
                    {"hostname": "qa.libreschedule.test", "service": "http://localhost:8081"},
                    {"service": "http_status:404"},
                ]
            },
        )

        # DNS records.
        records = {r["name"]: r for r in fake.dns["zone-1"]}
        self.assertEqual(records["app.libreschedule.test"]["type"], "CNAME")
        self.assertEqual(records["app.libreschedule.test"]["content"], f"{prod['id']}.cfargotunnel.com")
        self.assertEqual(records["app.libreschedule.test"]["proxied"], True)
        self.assertEqual(records["app.libreschedule.test"]["ttl"], 1)
        self.assertEqual(
            records["app.libreschedule.test"]["comment"],
            "LibreSchedule prod tunnel (managed by tools/cloudflare/setup.py)",
        )
        self.assertEqual(records["qa.libreschedule.test"]["content"], f"{qa['id']}.cfargotunnel.com")
        self.assertEqual(
            records["qa.libreschedule.test"]["comment"],
            "LibreSchedule qa tunnel (managed by tools/cloudflare/setup.py)",
        )

        # Access: QA only, owner email allow-list.
        self.assertEqual(len(fake.access_apps), 1)
        app = fake.access_apps[0]
        self.assertEqual(app["name"], "LibreSchedule QA")
        self.assertEqual(app["domain"], "qa.libreschedule.test")
        self.assertEqual(app["type"], "self_hosted")
        self.assertEqual(app["session_duration"], "24h")
        policy = app["policies"][0]
        self.assertEqual(policy["decision"], "allow")
        self.assertEqual(policy["include"], [{"email": {"email": "srinu1354@gmail.com"}}])
        self.assertFalse(any(a.get("domain") == "app.libreschedule.test" for a in fake.access_apps))

        # Never deletes, never prints secrets.
        self.assertFalse(any(c["method"] == "DELETE" for c in fake.calls))
        printed = out + err
        self.assertNotIn(TOKEN, printed)
        self.assertNotIn("tunnel-token-secret", printed)
        self.assertNotIn(TOKEN, self.state_path.read_text(encoding="utf-8"))
        self.assertIn("Mode: APPLY", out)
        self.assertIn("Result: READY", out)

        # Second run: everything reused/unchanged, no mutating calls.
        fake.calls.clear()
        code2, out2, err2 = self.run_setup(fake)
        self.assertEqual(code2, 0, out2 + err2)
        state2 = self.read_state()
        self.assertEqual(state2["counts"]["tunnels"], {"existed": 2})
        self.assertEqual(state2["counts"]["tunnel_configs"], {"unchanged": 2})
        self.assertEqual(state2["counts"]["dns"], {"unchanged": 2})
        self.assertEqual(state2["counts"]["access"], {"existed": 1})
        self.assertEqual(state2["access_app_id"], state["access_app_id"])
        self.assertEqual(
            [c["method"] for c in fake.calls if c["method"] != "GET"],
            [],
            "second run must be GET-only when nothing changed",
        )
        self.assertEqual(len(fake.tunnels), 2)
        self.assertEqual(len(fake.dns["zone-1"]), 2)
        self.assertEqual(len(fake.access_apps), 1)
        self.assertNotIn("tunnel-token-secret", out2 + err2)

    def test_dry_run_is_get_only_and_writes_no_state(self):
        fake = FakeCloudflare()
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 0, out + err)
        self.assertTrue(fake.calls)
        self.assertEqual([c["method"] for c in fake.calls if c["method"] != "GET"], [])
        self.assertFalse(self.state_path.exists())
        self.assertIn("Mode: DRY RUN", out)
        self.assertIn("would create", out)
        self.assertIn("State file: (not written in dry-run)", out)
        self.assertEqual(fake.tunnels, [])
        self.assertEqual(fake.dns, {})
        self.assertEqual(fake.access_apps, [])

    def test_dry_run_after_apply_reports_unchanged_without_touching_state(self):
        fake = FakeCloudflare()
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        self.state_path.unlink()
        fake.calls.clear()
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("would create", out)
        self.assertNotIn("would update", out)
        self.assertIn("Tunnels: 2 existed", out)
        self.assertIn("Tunnel configurations: 2 unchanged", out)
        self.assertIn("DNS records: 2 unchanged", out)
        self.assertIn("Access (QA): 1 existed", out)
        self.assertEqual([c["method"] for c in fake.calls if c["method"] != "GET"], [])
        self.assertFalse(self.state_path.exists())

    # -- pending / missing zone -----------------------------------------
    def test_pending_zone_creates_tunnels_configs_but_skips_dns_and_access(self):
        fake = FakeCloudflare(
            zones=[
                {
                    "id": "zone-1",
                    "name": "libreschedule.test",
                    "status": "pending",
                    "name_servers": ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"],
                }
            ]
        )
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["zone_status"], "pending")
        self.assertEqual(state["counts"]["tunnels"], {"created": 2})
        self.assertEqual(state["counts"]["tunnel_configs"], {"updated": 2})
        self.assertEqual(state["counts"]["dns"], {"skipped": 2})
        self.assertEqual(state["counts"]["access"], {"skipped": 1})
        self.assertFalse(any("dns_records" in c["path"] for c in fake.calls))
        self.assertFalse(any("/access/" in c["path"] for c in fake.calls))
        self.assertIn("status: pending", out)
        self.assertIn("ada.ns.cloudflare.com", out)
        self.assertIn("Result: NEEDS ZONE DELEGATION", out)
        self.assertTrue(any("ada.ns.cloudflare.com" in s for s in state["manual_steps"]))
        self.assertNotIn("tunnel-token-secret", out + err)

    def test_no_zone_needs_zone_but_still_creates_tunnels(self):
        fake = FakeCloudflare(zones=[])
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertIsNone(state["zone_id"])
        self.assertIsNone(state["zone_name"])
        self.assertEqual(state["counts"]["tunnels"], {"created": 2})
        self.assertEqual(state["counts"]["tunnel_configs"], {"skipped": 2})
        self.assertEqual(state["counts"]["dns"], {"skipped": 2})
        self.assertEqual(state["counts"]["access"], {"skipped": 1})
        self.assertIsNone(state["tunnels"]["prod"]["hostname"])
        self.assertEqual(state["tunnels"]["prod"]["origin"], "http://localhost:8080")
        self.assertFalse(any("dns_records" in c["path"] for c in fake.calls))
        self.assertFalse(any("/access/" in c["path"] for c in fake.calls))
        self.assertIn("Result: NEEDS ZONE", out)
        self.assertTrue(any("domain/zone" in s for s in state["manual_steps"]))

    def test_no_zone_reuses_existing_tunnels_on_rerun(self):
        fake = FakeCloudflare(zones=[])
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["counts"]["tunnels"], {"existed": 2})
        self.assertEqual(len(fake.tunnels), 2)

    # -- DNS -------------------------------------------------------------
    def test_existing_dns_record_with_wrong_content_is_updated_never_deleted(self):
        fake = FakeCloudflare()
        fake.add_tunnel("libreschedule-prod", "tid-prod", "tok-prod-secret")
        fake.add_tunnel("libreschedule-qa", "tid-qa", "tok-qa-secret")
        fake.dns["zone-1"] = [
            {
                "id": "dns-prod",
                "type": "CNAME",
                "name": "app.libreschedule.test",
                "content": "old-tunnel.cfargotunnel.com",
                "proxied": True,
                "ttl": 1,
                "comment": "old",
            },
            {
                "id": "dns-qa",
                "type": "CNAME",
                "name": "qa.libreschedule.test",
                "content": "tid-qa.cfargotunnel.com",
                "proxied": True,
                "ttl": 1,
                "comment": "LibreSchedule qa tunnel (managed by tools/cloudflare/setup.py)",
            },
        ]
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["counts"]["dns"], {"updated": 1, "unchanged": 1})
        self.assertEqual(state["counts"]["tunnels"], {"existed": 2})
        self.assertEqual(state["tunnel_tokens"]["prod"], "tok-prod-secret")
        records = {r["id"]: r for r in fake.dns["zone-1"]}
        self.assertEqual(set(records), {"dns-prod", "dns-qa"})
        self.assertEqual(records["dns-prod"]["content"], "tid-prod.cfargotunnel.com")
        self.assertEqual(records["dns-prod"]["comment"], "LibreSchedule prod tunnel (managed by tools/cloudflare/setup.py)")
        self.assertEqual(records["dns-qa"]["content"], "tid-qa.cfargotunnel.com")
        dns_puts = [c for c in fake.calls if c["method"] == "PUT" and c["path"].startswith("/zones/")]
        self.assertEqual([c["path"] for c in dns_puts], ["/zones/zone-1/dns_records/dns-prod"])
        self.assertFalse(any(c["method"] == "DELETE" for c in fake.calls))
        self.assertNotIn("tok-prod-secret", out + err)
        self.assertNotIn("tok-qa-secret", out + err)

    # -- Access ----------------------------------------------------------
    def test_access_org_missing_records_warning_and_manual_step(self):
        fake = FakeCloudflare(access_org=False)
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["counts"]["tunnels"], {"created": 2})
        self.assertEqual(state["counts"]["dns"], {"created": 2})
        self.assertEqual(state["counts"]["access"], {"skipped": 1})
        self.assertIsNone(state["access_app_id"])
        self.assertTrue(any("Access organization" in w for w in state["warnings"]))
        self.assertTrue(any("Zero Trust" in s for s in state["manual_steps"]))
        self.assertIn("Result: READY (manual follow-ups pending)", out)
        self.assertFalse(any(c["method"] == "POST" and c["path"].endswith("/access/apps") for c in fake.calls))

    def test_access_org_auto_created_when_api_allows_it(self):
        fake = FakeCloudflare(access_org=False, allow_org_create=True)
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertIsNotNone(fake.access_org)
        self.assertEqual(state["counts"]["access"], {"created": 1})
        self.assertIsNotNone(state["access_app_id"])
        self.assertEqual(state["manual_steps"], [])

    def test_access_permission_error_warns_and_continues(self):
        fake = FakeCloudflare()
        fake.injected[("GET", "/accounts/acc-1/access/organizations")] = [
            (403, {}, fail(10000, "Authentication error: token lacks Access: Apps and Policies: Edit"))
        ]
        fake.injected[("POST", "/accounts/acc-1/access/organizations")] = [
            (403, {}, fail(10000, "Authentication error: token lacks Access: Apps and Policies: Edit"))
        ]
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["counts"]["tunnels"], {"created": 2})
        self.assertEqual(state["counts"]["dns"], {"created": 2})
        self.assertEqual(state["counts"]["access"], {"skipped": 1})
        self.assertTrue(any("Access organization" in w for w in state["warnings"]))
        self.assertTrue(any("Zero Trust" in s for s in state["manual_steps"]))

    def test_access_app_falls_back_to_inline_policy_with_precedence(self):
        fake = FakeCloudflare(require_policy_precedence=True)
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["counts"]["access"], {"created": 1})
        self.assertEqual(len(fake.access_apps), 1)
        self.assertEqual(fake.access_apps[0]["policies"][0]["precedence"], 1)
        self.assertEqual(fake.access_policies, [])

    def test_access_app_falls_back_to_reusable_policy(self):
        fake = FakeCloudflare(require_separate_policies=True, require_policy_precedence=True)
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["counts"]["access"], {"created": 1})
        self.assertEqual(len(fake.access_policies), 1)
        self.assertEqual(fake.access_apps[0]["policies"], [{"id": fake.access_policies[0]["id"]}])
        self.assertIsNotNone(state["access_app_id"])

    def test_existing_access_app_is_reused(self):
        fake = FakeCloudflare()
        fake.access_apps.append(
            {"id": "app-existing", "name": "LibreSchedule QA", "domain": "qa.libreschedule.test"}
        )
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 0, out + err)
        state = self.read_state()
        self.assertEqual(state["counts"]["access"], {"existed": 1})
        self.assertEqual(state["access_app_id"], "app-existing")
        self.assertEqual(len(fake.access_apps), 1)
        self.assertFalse(any(c["method"] == "POST" and c["path"].endswith("/access/apps") for c in fake.calls))

    # -- retries / errors ------------------------------------------------
    def test_429_honors_retry_after_and_5xx_uses_backoff(self):
        fake = FakeCloudflare()
        fake.injected[("GET", "/user/tokens/verify")] = [
            (429, {"Retry-After": "1.5"}, fail(10000, "rate limited")),
            (503, {}, fail(1000, "service unavailable")),
        ]
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 0, out + err)
        self.assertEqual(fake.sleeps[:2], [1.5, 1.0])
        verify_calls = [c for c in fake.calls if c["path"] == "/user/tokens/verify"]
        self.assertEqual(len(verify_calls), 3)
        self.assertIn("retry 1/5", err)
        self.assertIn("retry 2/5", err)

    def test_persistent_5xx_retries_five_times_then_fails(self):
        fake = FakeCloudflare()
        fake.injected[("GET", "/accounts")] = [
            (503, {}, fail(1000, "service unavailable")) for _ in range(6)
        ]
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 1)
        self.assertEqual(fake.sleeps, [0.5, 1.0, 2.0, 4.0, 8.0])
        account_calls = [c for c in fake.calls if c["path"] == "/accounts"]
        self.assertEqual(len(account_calls), 6)
        self.assertIn("HTTP 503", err)
        self.assertIn("BLOCKED", err)

    def test_retry_after_http_date_parsing(self):
        self.assertAlmostEqual(setup.parse_retry_after("2"), 2.0)
        self.assertIsNone(setup.parse_retry_after("not-a-date"))
        past = "Wed, 21 Oct 2015 07:28:00 GMT"
        self.assertEqual(setup.parse_retry_after(past), 0.0)

    def test_api_redacts_every_known_secret(self):
        api = setup.CloudflareAPI(TOKEN, dry_run=True)
        api.add_secret("tunnel-token-XYZ")
        text = api.redact(f"a {TOKEN} b tunnel-token-XYZ c")
        self.assertNotIn(TOKEN, text)
        self.assertNotIn("tunnel-token-XYZ", text)
        self.assertEqual(text, "a [REDACTED] b [REDACTED] c")

    def test_missing_tunnel_permission_is_blocked_with_hint(self):
        fake = FakeCloudflare()
        fake.injected[("GET", "/accounts/acc-1/cfd_tunnel")] = [
            (403, {}, fail(10000, "Authentication error: missing Cloudflare Tunnel Edit"))
        ]
        code, out, err = self.run_setup(fake)
        self.assertEqual(code, 1)
        self.assertIn("Cloudflare Tunnel", err)
        self.assertIn("Result: BLOCKED", out)
        state = self.read_state()
        self.assertEqual(state["counts"]["tunnels"], {"skipped": 2})
        self.assertTrue(state["failures"])

    def test_pagination_collects_all_pages(self):
        accounts = [{"id": f"acc-{i}", "name": f"Acct {i}"} for i in range(120)]
        accounts.append({"id": "acc-libre", "name": "LibreSchedule"})
        fake = FakeCloudflare(accounts=accounts)
        # paginate() requests per_page=50; ensure all 3 pages are fetched.
        code, out, err = self.run_setup(fake, dry_run=True)
        self.assertEqual(code, 0, out + err)
        self.assertIn("Account: LibreSchedule (id acc-libre)", out)
        account_calls = [c for c in fake.calls if c["path"] == "/accounts"]
        self.assertEqual([c["query"]["page"] for c in account_calls], ["1", "2", "3"])

    def test_dry_run_guard_blocks_mutating_requests(self):
        api = setup.CloudflareAPI(TOKEN, dry_run=True, transport=lambda *a: (500, {}, b"{}"))
        with self.assertRaises(RuntimeError):
            api.post("/accounts", {"name": "x"})
        with self.assertRaises(RuntimeError):
            api.put("/accounts", {"name": "x"})


if __name__ == "__main__":
    unittest.main()
