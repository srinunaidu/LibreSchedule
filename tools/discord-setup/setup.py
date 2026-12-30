#!/usr/bin/env python3
"""Idempotently configure the LibreSchedule Discord server.

Python 3 standard library only. Reads the bot token from the
DISCORD_BOT_TOKEN environment variable (never from a file, never logged).

Usage:
    DISCORD_BOT_TOKEN=... python3 tools/discord-setup/setup.py --dry-run
    DISCORD_BOT_TOKEN=... python3 tools/discord-setup/setup.py

No deletions are ever performed. Existing resources are matched by name
(roles) or by (name, type) under their category (channels) and patched only
when they differ from manifest.json.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API_BASE = "https://discord.com/api/v10"
USER_AGENT = "DiscordBot (https://github.com/srinunaidu/LibreSchedule, 0.1)"

HERE = Path(__file__).resolve().parent
DEFAULT_MANIFEST = HERE / "manifest.json"
STATE_PATH = HERE / ".state.json"

PERMISSIONS = {
    "CREATE_INSTANT_INVITE": 1 << 0,
    "KICK_MEMBERS": 1 << 1,
    "BAN_MEMBERS": 1 << 2,
    "ADMINISTRATOR": 1 << 3,
    "MANAGE_CHANNELS": 1 << 4,
    "MANAGE_GUILD": 1 << 5,
    "ADD_REACTIONS": 1 << 6,
    "VIEW_AUDIT_LOG": 1 << 7,
    "PRIORITY_SPEAKER": 1 << 8,
    "STREAM": 1 << 9,
    "VIEW_CHANNEL": 1 << 10,
    "SEND_MESSAGES": 1 << 11,
    "SEND_TTS_MESSAGES": 1 << 12,
    "MANAGE_MESSAGES": 1 << 13,
    "EMBED_LINKS": 1 << 14,
    "ATTACH_FILES": 1 << 15,
    "READ_MESSAGE_HISTORY": 1 << 16,
    "MENTION_EVERYONE": 1 << 17,
    "USE_EXTERNAL_EMOJIS": 1 << 18,
    "VIEW_GUILD_INSIGHTS": 1 << 19,
    "CONNECT": 1 << 20,
    "SPEAK": 1 << 21,
    "MUTE_MEMBERS": 1 << 22,
    "DEAFEN_MEMBERS": 1 << 23,
    "MOVE_MEMBERS": 1 << 24,
    "USE_VAD": 1 << 25,
    "CHANGE_NICKNAME": 1 << 26,
    "MANAGE_NICKNAMES": 1 << 27,
    "MANAGE_ROLES": 1 << 28,
    "MANAGE_WEBHOOKS": 1 << 29,
    "MANAGE_GUILD_EXPRESSIONS": 1 << 30,
    "USE_APPLICATION_COMMANDS": 1 << 31,
    "REQUEST_TO_SPEAK": 1 << 32,
    "MANAGE_EVENTS": 1 << 33,
    "MANAGE_THREADS": 1 << 34,
    "CREATE_PUBLIC_THREADS": 1 << 35,
    "CREATE_PRIVATE_THREADS": 1 << 36,
    "USE_EXTERNAL_STICKERS": 1 << 37,
    "SEND_MESSAGES_IN_THREADS": 1 << 38,
    "USE_EMBEDDED_ACTIVITIES": 1 << 39,
    "MODERATE_MEMBERS": 1 << 40,
    "USE_SOUNDBOARD": 1 << 42,
    "CREATE_GUILD_EXPRESSIONS": 1 << 43,
    "CREATE_EVENTS": 1 << 44,
    "USE_EXTERNAL_SOUNDS": 1 << 45,
    "SEND_VOICE_MESSAGES": 1 << 46,
}

CHANNEL_TYPES = {"text": 0, "voice": 2, "category": 4, "forum": 15}
CHANNEL_STAT_KIND = {
    "text": "channels_text",
    "forum": "channels_forum",
    "voice": "channels_voice",
}
STAT_ORDER = [
    "roles",
    "categories",
    "channels_text",
    "channels_forum",
    "channels_voice",
    "overwrites",
    "welcome_screen",
    "start_here_message",
    "webhook",
    "onboarding",
    "invite",
]


def bits(names):
    """Convert permission names to an integer bitfield."""
    value = 0
    for name in names or []:
        if name not in PERMISSIONS:
            raise ValueError(f"unknown permission name in manifest: {name}")
        value |= PERMISSIONS[name]
    return value


def gen_snowflake():
    """Generate a Discord-like snowflake string for new onboarding objects."""
    discord_epoch = 1420070400000
    ms = int(time.time() * 1000) - discord_epoch
    low = int(time.time_ns()) & 0xFFF
    return str((ms << 22) | low)


class DiscordError(Exception):
    def __init__(self, method, path, status, code=None, message=None, errors=None):
        self.method = method
        self.path = path
        self.status = status
        self.code = code
        self.message = message
        self.errors = errors
        text = f"HTTP {status} | {method} {path}"
        detail = []
        if code is not None:
            detail.append(f"code={code}")
        if message:
            detail.append(str(message))
        if errors:
            try:
                detail.append("errors=" + json.dumps(errors)[:400])
            except (TypeError, ValueError):
                pass
        if detail:
            text += " | " + ", ".join(detail)
        super().__init__(text)


class DiscordAPI:
    def __init__(self, token, dry_run=False):
        self._token = token
        self.dry_run = dry_run

    def _headers(self):
        return {
            "Authorization": "Bot " + self._token,
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
        }

    def _respect_bucket(self, headers):
        if headers is None:
            return
        remaining = headers.get("X-RateLimit-Remaining")
        reset_after = headers.get("X-RateLimit-Reset-After")
        if remaining == "0" and reset_after:
            try:
                delay = float(reset_after)
            except (TypeError, ValueError):
                return
            if delay > 0:
                time.sleep(min(delay, 120.0) + 0.05)

    def request(self, method, path, payload=None, allow_404=False):
        if self.dry_run and method != "GET":
            raise RuntimeError(f"internal error: attempted {method} during dry run")

        url = API_BASE + path
        attempts = 0
        while True:
            data = None
            if payload is not None:
                data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method=method)
            for key, value in self._headers().items():
                req.add_header(key, value)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read()
                    headers = resp.headers
                    self._respect_bucket(headers)
                    if not raw:
                        return None
                    try:
                        return json.loads(raw.decode("utf-8"))
                    except ValueError:
                        return None
            except urllib.error.HTTPError as exc:
                status = exc.code
                headers = exc.headers
                raw = b""
                try:
                    raw = exc.read()
                except Exception:
                    raw = b""
                body = {}
                if raw:
                    try:
                        parsed = json.loads(raw.decode("utf-8"))
                        if isinstance(parsed, dict):
                            body = parsed
                    except ValueError:
                        body = {}
                if status == 429 and attempts < 5:
                    delays = []
                    retry_after = body.get("retry_after")
                    if isinstance(retry_after, (int, float)):
                        delays.append(float(retry_after))
                    reset_after = headers.get("X-RateLimit-Reset-After") if headers else None
                    if reset_after:
                        try:
                            delays.append(float(reset_after))
                        except (TypeError, ValueError):
                            pass
                    delay = max(delays) if delays else 1.0
                    attempts += 1
                    print(
                        f"[rate-limit] HTTP 429 on {method} {path}; sleeping {delay:.2f}s "
                        f"(retry {attempts}/5)",
                        file=sys.stderr,
                    )
                    time.sleep(max(delay, 0.0) + 0.1)
                    continue
                if status == 404 and allow_404:
                    return None
                raise DiscordError(
                    method,
                    path,
                    status,
                    body.get("code"),
                    body.get("message"),
                    body.get("errors"),
                )
            except urllib.error.URLError as exc:
                raise DiscordError(method, path, 0, None, f"network error: {exc.reason}")
            except TimeoutError:
                raise DiscordError(method, path, 0, None, "network timeout")


class Stats:
    def __init__(self):
        self.data = {}

    def add(self, kind, outcome, count=1):
        bucket = self.data.setdefault(kind, {"created": 0, "updated": 0, "unchanged": 0})
        bucket[outcome] = bucket.get(outcome, 0) + count


def overwrite_matches(existing_ows, ow):
    for cur in existing_ows or []:
        if cur.get("id") == ow["id"] and cur.get("type", 0) == 0:
            return (
                int(cur.get("allow") or 0) == int(ow["allow"])
                and int(cur.get("deny") or 0) == int(ow["deny"])
            )
    return False


def merge_overwrite_specs(base, extra):
    """Merge category and channel overwrite specs.

    A channel-level deny removes the same permission from a category-level
    allow (and vice versa), matching how an explicit channel overwrite
    overrides the inherited category setting.
    """
    merged = {}

    def validate(names):
        for name in names:
            if name not in PERMISSIONS:
                raise ValueError(f"unknown permission name in manifest: {name}")

    for spec in base or []:
        allow = set(spec.get("allow", []))
        deny = set(spec.get("deny", []))
        validate(allow | deny)
        entry = merged.setdefault(spec["target"], {"allow": set(), "deny": set()})
        entry["allow"] = (entry["allow"] | allow) - deny
        entry["deny"] = (entry["deny"] | deny) - allow
    for spec in extra or []:
        allow = set(spec.get("allow", []))
        deny = set(spec.get("deny", []))
        validate(allow | deny)
        entry = merged.setdefault(spec["target"], {"allow": set(), "deny": set()})
        entry["allow"] = (entry["allow"] | allow) - deny
        entry["deny"] = (entry["deny"] | deny) - allow
    return merged


def resolve_overwrites(base, extra, role_ids):
    merged = merge_overwrite_specs(base, extra)
    resolved = []
    missing = []
    for target, entry in merged.items():
        rid = role_ids.get(target)
        if not rid:
            missing.append(target)
            continue
        allow = bits(entry["allow"])
        deny = bits(entry["deny"])
        allow &= ~deny
        resolved.append(
            {
                "id": rid,
                "label": target,
                "allow": str(allow),
                "deny": str(deny),
            }
        )
    return resolved, missing


def api_overwrite_list(resolved):
    return [
        {"id": ow["id"], "type": 0, "allow": ow["allow"], "deny": ow["deny"]}
        for ow in resolved
    ]


def run(manifest, client, guild_entry, dry_run):
    stats = Stats()
    warnings = []
    failures = []

    def warn(msg):
        warnings.append(msg)
        print(f"[warning] {msg}")

    def fail(msg):
        failures.append(msg)
        print(f"[error] {msg}")

    guild_id = str(guild_entry["id"])
    result = {
        "guild_id": guild_id,
        "guild_name": guild_entry.get("name") or "",
        "stats": stats.data,
        "warnings": warnings,
        "failures": failures,
        "invite_url": None,
        "webhook_url": None,
        "start_here_message_id": None,
    }

    try:
        guild = client.request("GET", f"/guilds/{guild_id}")
    except DiscordError as exc:
        fail(f"fetch guild {guild_id}: {exc}")
        return result

    result["guild_name"] = guild.get("name") or result["guild_name"]
    print(f"Guild: {result['guild_name']} (id {guild_id})")

    role_ids = {"@everyone": guild_id}

    # ------------------------------------------------------------------ roles
    try:
        existing_roles = client.request("GET", f"/guilds/{guild_id}/roles") or []
    except DiscordError as exc:
        fail(f"list roles: {exc}")
        existing_roles = []
    roles_by_name = {}
    for role in existing_roles:
        roles_by_name[(role.get("name") or "").lower()] = role

    for spec in manifest.get("roles", []):
        name = spec["name"]
        desired_perms = str(bits(spec.get("permissions", [])))
        desired_color = int(spec.get("color", 0))
        desired_hoist = bool(spec.get("hoist", False))
        desired_mention = bool(spec.get("mentionable", False))
        existing = roles_by_name.get(name.lower())
        if existing is None:
            print(f"[create] role {name}")
            if dry_run:
                synthetic = {
                    "id": f"dry-role-{name}",
                    "name": name,
                    "permissions": desired_perms,
                    "color": desired_color,
                    "hoist": desired_hoist,
                    "mentionable": desired_mention,
                }
                roles_by_name[name.lower()] = synthetic
                role_ids[name] = synthetic["id"]
                stats.add("roles", "created")
                continue
            payload = {
                "name": name,
                "color": desired_color,
                "hoist": desired_hoist,
                "permissions": desired_perms,
                "mentionable": desired_mention,
            }
            try:
                created = client.request("POST", f"/guilds/{guild_id}/roles", payload)
                stats.add("roles", "created")
                roles_by_name[name.lower()] = created
                role_ids[name] = str(created["id"])
                print(f"  -> id {created['id']}")
            except DiscordError as exc:
                fail(f"create role {name}: {exc}")
            continue

        role_ids[name] = str(existing["id"])
        diffs = []
        if int(existing.get("permissions") or 0) != int(desired_perms):
            diffs.append("permissions")
        if int(existing.get("color") or 0) != desired_color:
            diffs.append("color")
        if bool(existing.get("hoist")) != desired_hoist:
            diffs.append("hoist")
        if bool(existing.get("mentionable")) != desired_mention:
            diffs.append("mentionable")
        if not diffs:
            stats.add("roles", "unchanged")
            continue
        print(f"[update] role {name} ({', '.join(diffs)})")
        if dry_run:
            stats.add("roles", "updated")
            continue
        payload = {
            "color": desired_color,
            "hoist": desired_hoist,
            "permissions": desired_perms,
            "mentionable": desired_mention,
        }
        try:
            updated = client.request("PATCH", f"/guilds/{guild_id}/roles/{existing['id']}", payload)
            stats.add("roles", "updated")
            roles_by_name[name.lower()] = updated
        except DiscordError as exc:
            fail(f"update role {name}: {exc}")

    # --------------------------------------------------------------- channels
    try:
        existing_channels = client.request("GET", f"/guilds/{guild_id}/channels") or []
    except DiscordError as exc:
        fail(f"list channels: {exc}")
        existing_channels = []

    channel_ids = {}
    channel_real = {}

    def apply_overwrites(channel_id, existing_ows, desired, channel_is_new, label):
        if channel_is_new:
            for _ in desired:
                stats.add("overwrites", "created")
            return
        existing_map = {}
        for ow in existing_ows or []:
            if ow.get("type", 0) == 0:
                existing_map[ow.get("id")] = ow
        for ow in desired:
            cur = existing_map.get(ow["id"])
            if (
                cur is not None
                and int(cur.get("allow") or 0) == int(ow["allow"])
                and int(cur.get("deny") or 0) == int(ow["deny"])
            ):
                stats.add("overwrites", "unchanged")
                continue
            outcome = "created" if cur is None else "updated"
            if dry_run:
                print(f"[dry-run] would {outcome} overwrite on {label} for {ow['label']}")
                stats.add("overwrites", outcome)
                continue
            print(f"[{outcome}] overwrite on {label} for {ow['label']}")
            try:
                client.request(
                    "PUT",
                    f"/channels/{channel_id}/permissions/{ow['id']}",
                    {"type": 0, "allow": ow["allow"], "deny": ow["deny"]},
                )
                stats.add("overwrites", outcome)
            except DiscordError as exc:
                fail(f"set overwrite on {label} for {ow['label']}: {exc}")

    for cat in manifest.get("categories", []):
        cat_name = cat["name"]
        cat_type = CHANNEL_TYPES["category"]
        existing_cat = next(
            (
                c
                for c in existing_channels
                if c.get("type") == cat_type
                and (c.get("name") or "").lower() == cat_name.lower()
                and not c.get("parent_id")
            ),
            None,
        )
        desired_cat_ows, missing_targets = resolve_overwrites([], cat.get("overwrites", []), role_ids)
        for target in missing_targets:
            warn(f"category {cat_name}: role {target!r} not available; overwrite skipped")

        cat_id = None
        cat_is_new = False
        outcome = None
        if existing_cat is None:
            print(f"[create] category {cat_name}")
            if dry_run:
                cat_id = f"dry-cat-{cat_name}"
                cat_is_new = True
                stats.add("categories", "created")
                for _ in desired_cat_ows:
                    stats.add("overwrites", "created")
            else:
                payload = {
                    "name": cat_name,
                    "type": cat_type,
                    "permission_overwrites": api_overwrite_list(desired_cat_ows),
                }
                try:
                    created = client.request("POST", f"/guilds/{guild_id}/channels", payload)
                    stats.add("categories", "created")
                    for _ in desired_cat_ows:
                        stats.add("overwrites", "created")
                    existing_channels.append(created)
                    cat_id = str(created["id"])
                    cat_is_new = True
                    print(f"  -> id {cat_id}")
                except DiscordError as exc:
                    fail(f"create category {cat_name}: {exc}")
        else:
            cat_id = str(existing_cat["id"])
            ows_changed = any(
                not overwrite_matches(existing_cat.get("permission_overwrites"), ow)
                for ow in desired_cat_ows
            )
            if ows_changed:
                print(f"[update] category {cat_name} (permissions)")
                apply_overwrites(
                    cat_id,
                    existing_cat.get("permission_overwrites"),
                    desired_cat_ows,
                    False,
                    f"category {cat_name}",
                )
                stats.add("categories", "updated")
            else:
                stats.add("categories", "unchanged")
                for _ in desired_cat_ows:
                    stats.add("overwrites", "unchanged")

        if cat_id is None:
            warn(f"skipping channels in category {cat_name}: category was not created")
            continue

        for ch in cat.get("channels", []):
            ch_name = ch["name"]
            ch_kind = ch["type"]
            ch_type = CHANNEL_TYPES[ch_kind]
            key = ch_name.lower()
            stat_kind = CHANNEL_STAT_KIND[ch_kind]
            existing_ch = next(
                (
                    c
                    for c in existing_channels
                    if c.get("type") == ch_type
                    and (c.get("name") or "").lower() == key
                    and str(c.get("parent_id")) == str(cat_id)
                ),
                None,
            )
            desired_ows, missing_targets = resolve_overwrites(
                cat.get("overwrites", []), ch.get("overwrites", []), role_ids
            )
            for target in missing_targets:
                warn(f"channel #{ch_name}: role {target!r} not available; overwrite skipped")

            if existing_ch is None:
                print(f"[create] {ch_kind} channel #{ch_name} in {cat_name}")
                if dry_run:
                    stats.add(stat_kind, "created")
                    for _ in desired_ows:
                        stats.add("overwrites", "created")
                    channel_ids[key] = f"dry-channel-{ch_name}"
                    channel_real[key] = False
                    continue
                payload = {
                    "name": ch_name,
                    "type": ch_type,
                    "parent_id": cat_id,
                    "permission_overwrites": api_overwrite_list(desired_ows),
                }
                if ch_kind in ("text", "forum") and ch.get("topic"):
                    payload["topic"] = ch["topic"]
                if ch_kind == "forum" and ch.get("tags"):
                    payload["available_tags"] = [
                        {"name": tag, "moderated": False} for tag in ch["tags"]
                    ]
                try:
                    created = client.request("POST", f"/guilds/{guild_id}/channels", payload)
                    stats.add(stat_kind, "created")
                    for _ in desired_ows:
                        stats.add("overwrites", "created")
                    existing_channels.append(created)
                    channel_ids[key] = str(created["id"])
                    channel_real[key] = True
                    print(f"  -> id {created['id']}")
                except DiscordError as exc:
                    fail(f"create {ch_kind} channel #{ch_name}: {exc}")
                continue

            channel_ids[key] = str(existing_ch["id"])
            channel_real[key] = True

            ch_changes = []
            if ch_kind in ("text", "forum") and (existing_ch.get("topic") or "") != (ch.get("topic") or ""):
                ch_changes.append("topic")
            tags_to_add = []
            if ch_kind == "forum" and ch.get("tags"):
                have = {(t.get("name") or "").lower() for t in (existing_ch.get("available_tags") or [])}
                tags_to_add = [t for t in ch["tags"] if t.lower() not in have]
                if tags_to_add:
                    ch_changes.append("tags")
            ows_changed = any(
                not overwrite_matches(existing_ch.get("permission_overwrites"), ow)
                for ow in desired_ows
            )
            if ows_changed:
                ch_changes.append("permissions")

            if not ch_changes:
                stats.add(stat_kind, "unchanged")
                for _ in desired_ows:
                    stats.add("overwrites", "unchanged")
                continue

            print(f"[update] {ch_kind} channel #{ch_name} ({', '.join(ch_changes)})")
            meta_changed = bool(tags_to_add) or "topic" in ch_changes
            meta_ok = True
            if meta_changed:
                if dry_run:
                    print(f"[dry-run] would update metadata for #{ch_name}")
                else:
                    patch = {}
                    if "topic" in ch_changes:
                        patch["topic"] = ch.get("topic") or ""
                    if tags_to_add:
                        keep = []
                        for t in existing_ch.get("available_tags") or []:
                            entry = {
                                "name": t.get("name"),
                                "moderated": bool(t.get("moderated", False)),
                            }
                            if t.get("id"):
                                entry["id"] = t["id"]
                            if t.get("emoji_id"):
                                entry["emoji_id"] = t["emoji_id"]
                            if t.get("emoji_name"):
                                entry["emoji_name"] = t["emoji_name"]
                            keep.append(entry)
                        keep.extend({"name": tag, "moderated": False} for tag in tags_to_add)
                        patch["available_tags"] = keep
                    try:
                        updated = client.request("PATCH", f"/channels/{existing_ch['id']}", patch)
                        if isinstance(updated, dict):
                            existing_ch = updated
                    except DiscordError as exc:
                        fail(f"update channel #{ch_name}: {exc}")
                        meta_ok = False

            if ows_changed:
                apply_overwrites(
                    channel_ids[key],
                    existing_ch.get("permission_overwrites"),
                    desired_ows,
                    False,
                    f"#{ch_name}",
                )
            else:
                for _ in desired_ows:
                    stats.add("overwrites", "unchanged")

            if meta_ok:
                stats.add(stat_kind, "updated")

    # -------------------------------------------------- #start-here seed post
    msg_spec = manifest.get("start_here_message") or {}
    if msg_spec:
        msg_channel = msg_spec.get("channel", "start-here")
        cid = channel_ids.get(msg_channel.lower())
        if not cid:
            if dry_run:
                stats.add("start_here_message", "created")
            else:
                warn(f"start-here message skipped: channel #{msg_channel} not available")
        elif not channel_real.get(msg_channel.lower(), True):
            stats.add("start_here_message", "created")
        else:
            try:
                msgs = client.request("GET", f"/channels/{cid}/messages?limit=1") or []
                if msgs:
                    stats.add("start_here_message", "unchanged")
                    result["start_here_message_id"] = str(msgs[0].get("id")) if msgs[0].get("id") else None
                    print(f"[keep] #{msg_channel} already has messages; not seeding")
                else:
                    print(f"[create] seed message in #{msg_channel}")
                    if dry_run:
                        stats.add("start_here_message", "created")
                    else:
                        posted = client.request(
                            "POST", f"/channels/{cid}/messages", {"content": msg_spec["content"]}
                        )
                        stats.add("start_here_message", "created")
                        if posted and posted.get("id"):
                            result["start_here_message_id"] = str(posted["id"])
            except DiscordError as exc:
                warn(f"start-here message: {exc}")

    # ------------------------------------------------------------- webhook
    wh_spec = manifest.get("webhook") or {}
    if wh_spec:
        wh_channel = wh_spec.get("channel", "dev")
        cid = channel_ids.get(wh_channel.lower())
        if not cid:
            if dry_run:
                stats.add("webhook", "created")
            else:
                fail(f"webhook skipped: channel #{wh_channel} not available")
        elif not channel_real.get(wh_channel.lower(), True):
            stats.add("webhook", "created")
        else:
            try:
                hooks = client.request("GET", f"/channels/{cid}/webhooks") or []
                hook = next(
                    (
                        h
                        for h in hooks
                        if (h.get("name") or "").lower() == wh_spec["name"].lower()
                        and h.get("type") == 1
                    ),
                    None,
                )
                if hook:
                    stats.add("webhook", "unchanged")
                    result["webhook_url"] = hook.get("url")
                    print(f"[keep] webhook {wh_spec['name']} already exists in #{wh_channel}")
                    if not hook.get("url"):
                        warn(
                            "existing webhook found but its URL was not returned by the API; "
                            "copy it from the channel's Integrations settings"
                        )
                else:
                    print(f"[create] webhook {wh_spec['name']} in #{wh_channel}")
                    if dry_run:
                        stats.add("webhook", "created")
                    else:
                        created_hook = client.request(
                            "POST", f"/channels/{cid}/webhooks", {"name": wh_spec["name"]}
                        )
                        stats.add("webhook", "created")
                        if created_hook:
                            result["webhook_url"] = created_hook.get("url")
            except DiscordError as exc:
                fail(f"webhook {wh_spec.get('name')}: {exc}")

    # -------------------------------------------------------------- invite
    inv_spec = manifest.get("invite") or {}
    if inv_spec:
        inv_channel = inv_spec.get("channel", "general")
        cid = channel_ids.get(inv_channel.lower())
        if not cid:
            if dry_run:
                stats.add("invite", "created")
            else:
                fail(f"invite skipped: channel #{inv_channel} not available")
        elif not channel_real.get(inv_channel.lower(), True):
            stats.add("invite", "created")
        else:
            existing_invite = None
            try:
                invites = client.request("GET", f"/channels/{cid}/invites") or []
                existing_invite = next(
                    (
                        i
                        for i in invites
                        if i.get("max_age") == 0 and i.get("max_uses") == 0 and i.get("code")
                    ),
                    None,
                )
            except DiscordError as exc:
                warn(f"could not list invites on #{inv_channel}: {exc}")
            if existing_invite:
                invite_url = f"https://discord.gg/{existing_invite['code']}"
                result["invite_url"] = invite_url
                stats.add("invite", "unchanged")
                print(f"[keep] existing permanent invite {invite_url}")
            else:
                print(f"[create] permanent invite on #{inv_channel}")
                if dry_run:
                    stats.add("invite", "created")
                else:
                    try:
                        created_inv = client.request(
                            "POST", f"/channels/{cid}/invites", {"max_age": 0, "max_uses": 0}
                        )
                        stats.add("invite", "created")
                        if created_inv and created_inv.get("code"):
                            invite_url = f"https://discord.gg/{created_inv['code']}"
                            result["invite_url"] = invite_url
                            print(f"  -> {invite_url}")
                    except DiscordError as exc:
                        fail(f"create invite: {exc}")

    # ------------------------------------------------------- welcome screen
    ws_spec = manifest.get("welcome_screen") or {}
    if ws_spec and "COMMUNITY" not in (guild.get("features") or []):
        warn(
            "welcome screen skipped: guild does not have the COMMUNITY feature enabled "
            "(enable Community, then re-run, or finish in Server Settings > Welcome Screen)"
        )
    elif ws_spec:
        ws_missing = False
        ws_channels_payload = []
        for entry in ws_spec.get("welcome_channels", []):
            chid = channel_ids.get(str(entry.get("channel", "")).lower())
            if not chid:
                ws_missing = True
                warn(f"welcome screen: channel #{entry.get('channel')} not available")
                continue
            ws_channels_payload.append(
                {
                    "channel_id": chid,
                    "description": entry.get("description", ""),
                    "emoji_name": entry.get("emoji_name"),
                }
            )
        if ws_missing or not ws_channels_payload:
            warn("welcome screen skipped: required channels are missing")
        else:
            ws_payload = {
                "enabled": bool(ws_spec.get("enabled", True)),
                "description": ws_spec.get("description", ""),
                "welcome_channels": ws_channels_payload,
            }
            existing_ws = None
            try:
                existing_ws = client.request(
                    "GET", f"/guilds/{guild_id}/welcome-screen", allow_404=True
                )
            except DiscordError as exc:
                warn(f"could not read welcome screen: {exc}")

            def ws_matches(existing):
                if not isinstance(existing, dict):
                    return False
                if "enabled" in existing and bool(existing.get("enabled")) != ws_payload["enabled"]:
                    return False
                if ws_payload["enabled"] and not existing.get("description"):
                    return False
                if (existing.get("description") or "") != ws_payload["description"]:
                    return False
                ex_channels = existing.get("welcome_channels") or []
                if len(ex_channels) != len(ws_payload["welcome_channels"]):
                    return False
                for want, got in zip(ws_payload["welcome_channels"], ex_channels):
                    if str(got.get("channel_id")) != str(want["channel_id"]):
                        return False
                    if (got.get("description") or "") != want["description"]:
                        return False
                    if (got.get("emoji_name") or "") != (want.get("emoji_name") or ""):
                        return False
                return True

            if ws_matches(existing_ws):
                stats.add("welcome_screen", "unchanged")
            else:
                print("[update] welcome screen")
                if dry_run:
                    stats.add("welcome_screen", "updated")
                else:
                    try:
                        client.request("PATCH", f"/guilds/{guild_id}/welcome-screen", ws_payload)
                        stats.add("welcome_screen", "updated")
                    except DiscordError as exc:
                        warn(
                            "welcome screen update failed (finish in Server Settings > Welcome Screen): "
                            f"{exc}"
                        )

    # ----------------------------------------------------------- onboarding
    ob_spec = manifest.get("onboarding")
    if ob_spec:
        features = guild.get("features") or []
        if "COMMUNITY" not in features:
            warn(
                "onboarding skipped: guild does not have the COMMUNITY feature enabled "
                "(enable Community, then re-run, or finish in Server Settings > Onboarding)"
            )
        else:
            ids_ok = True
            default_channel_ids = []
            for name in ob_spec.get("default_channels", []):
                cid = channel_ids.get(name.lower())
                if not cid:
                    ids_ok = False
                    warn(f"onboarding: default channel #{name} not available")
                else:
                    default_channel_ids.append(cid)
            prompt_spec = ob_spec.get("prompt") or {}
            existing_ob = None
            try:
                existing_ob = client.request(
                    "GET", f"/guilds/{guild_id}/onboarding", allow_404=True
                )
            except DiscordError:
                existing_ob = None
            existing_prompts = (existing_ob or {}).get("prompts") or []
            ex_prompt = next(
                (p for p in existing_prompts if (p.get("title") or "") == prompt_spec.get("title")),
                None,
            )
            ex_options = {o.get("title"): o for o in (ex_prompt or {}).get("options", [])}

            options_payload = []
            roles_ok = True
            for opt in prompt_spec.get("options", []):
                opt_role_ids = []
                for rname in opt.get("roles", []):
                    rid = role_ids.get(rname)
                    if not rid:
                        roles_ok = False
                        warn(f"onboarding: role {rname!r} not available for option {opt.get('title')!r}")
                    else:
                        opt_role_ids.append(rid)
                ex_opt = ex_options.get(opt.get("title"), {})
                options_payload.append(
                    {
                        "id": ex_opt.get("id") or gen_snowflake(),
                        "title": opt.get("title"),
                        "description": opt.get("description"),
                        "role_ids": opt_role_ids,
                        "channel_ids": [
                            channel_ids[c.lower()]
                            for c in opt.get("channels", [])
                            if channel_ids.get(c.lower())
                        ],
                        "emoji_id": None,
                        "emoji_name": None,
                        "emoji_animated": None,
                    }
                )
            if not ids_ok or not roles_ok or not prompt_spec:
                warn("onboarding skipped: required channels or roles are unavailable")
            else:
                prompt_payload = {
                    "id": (ex_prompt or {}).get("id") or gen_snowflake(),
                    "title": prompt_spec.get("title"),
                    "type": prompt_spec.get("type", 0),
                    "single_select": bool(prompt_spec.get("single_select", True)),
                    "required": bool(prompt_spec.get("required", False)),
                    "in_onboarding": bool(prompt_spec.get("in_onboarding", True)),
                    "options": options_payload,
                }

                def convert_existing_prompt(prompt):
                    options = []
                    for opt in prompt.get("options") or []:
                        emoji = opt.get("emoji") or {}
                        options.append(
                            {
                                "id": opt.get("id") or gen_snowflake(),
                                "title": opt.get("title"),
                                "description": opt.get("description"),
                                "role_ids": opt.get("role_ids") or [],
                                "channel_ids": opt.get("channel_ids") or [],
                                "emoji_id": emoji.get("id"),
                                "emoji_name": emoji.get("name"),
                                "emoji_animated": emoji.get("animated"),
                            }
                        )
                    return {
                        "id": prompt.get("id") or gen_snowflake(),
                        "title": prompt.get("title"),
                        "type": prompt.get("type", 0),
                        "single_select": bool(prompt.get("single_select", True)),
                        "required": bool(prompt.get("required", False)),
                        "in_onboarding": bool(prompt.get("in_onboarding", True)),
                        "options": options,
                    }

                # Preserve any unrelated existing prompts (no deletions).
                other_prompts = [
                    convert_existing_prompt(p)
                    for p in existing_prompts
                    if (p.get("title") or "") != prompt_payload["title"]
                ]
                ob_payload = {
                    "enabled": bool(ob_spec.get("enabled", True)),
                    "mode": int(ob_spec.get("mode", 0)),
                    "default_channel_ids": default_channel_ids,
                    "prompts": other_prompts + [prompt_payload],
                }

                def ob_matches(existing):
                    if not isinstance(existing, dict):
                        return False
                    if bool(existing.get("enabled")) != ob_payload["enabled"]:
                        return False
                    if existing.get("mode", 0) != ob_payload["mode"]:
                        return False
                    if sorted(str(x) for x in (existing.get("default_channel_ids") or [])) != sorted(
                        str(x) for x in default_channel_ids
                    ):
                        return False
                    ex_p = next(
                        (
                            p
                            for p in (existing.get("prompts") or [])
                            if (p.get("title") or "") == prompt_payload["title"]
                        ),
                        None,
                    )
                    if not ex_p:
                        return False
                    if bool(ex_p.get("single_select")) != prompt_payload["single_select"]:
                        return False
                    if bool(ex_p.get("required")) != prompt_payload["required"]:
                        return False
                    if bool(ex_p.get("in_onboarding")) != prompt_payload["in_onboarding"]:
                        return False
                    if ex_p.get("type") != prompt_payload["type"]:
                        return False
                    ex_opts = {o.get("title"): o for o in ex_p.get("options", [])}
                    for want in options_payload:
                        got = ex_opts.get(want["title"])
                        if not got:
                            return False
                        if sorted(str(x) for x in (got.get("role_ids") or [])) != sorted(
                            str(x) for x in want["role_ids"]
                        ):
                            return False
                    return True

                if ob_matches(existing_ob):
                    stats.add("onboarding", "unchanged")
                else:
                    print("[update] onboarding (default channels + role prompt)")
                    if dry_run:
                        stats.add("onboarding", "updated")
                    else:
                        try:
                            client.request("PUT", f"/guilds/{guild_id}/onboarding", ob_payload)
                            stats.add("onboarding", "updated")
                        except DiscordError as exc:
                            warn(
                                "onboarding update failed (finish in Server Settings > Onboarding): "
                                f"{exc}"
                            )

    return result


def print_summary(result, dry_run):
    print()
    print("=== Summary ===")
    if dry_run:
        print("Mode: DRY RUN (no changes made, no state saved)")
    print(f"Guild: {result['guild_name']} (id {result['guild_id']})")
    for kind in STAT_ORDER:
        bucket = result["stats"].get(kind)
        if bucket:
            print(
                f"  {kind}: {bucket.get('created', 0)} created, "
                f"{bucket.get('updated', 0)} updated, "
                f"{bucket.get('unchanged', 0)} unchanged"
            )
    if result.get("invite_url"):
        print(f"Invite URL: {result['invite_url']}")
    else:
        print("Invite URL: (not created) ")
    print("Webhook URL: stored in .state.json only (not printed)")
    if result.get("start_here_message_id"):
        print(f"Start-here message id: {result['start_here_message_id']}")
    if result["warnings"]:
        print(f"Warnings ({len(result['warnings'])}):")
        for item in result["warnings"]:
            print(f"  - {item}")
    if result["failures"]:
        print(f"Failures ({len(result['failures'])}):")
        for item in result["failures"]:
            print(f"  - {item}")


def write_state(state):
    fd = os.open(str(STATE_PATH), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, sort_keys=True)
        handle.write("\n")
    os.chmod(STATE_PATH, 0o600)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently configure the LibreSchedule Discord server from manifest.json. "
            "Reads the bot token from the DISCORD_BOT_TOKEN environment variable."
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="show planned changes without modifying Discord and without writing .state.json",
    )
    parser.add_argument(
        "--manifest",
        default=str(DEFAULT_MANIFEST),
        help="path to manifest.json (default: tools/discord-setup/manifest.json)",
    )
    args = parser.parse_args(argv)

    token = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
    if not token:
        print("ERROR: DISCORD_BOT_TOKEN environment variable is not set.", file=sys.stderr)
        return 1

    try:
        manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"ERROR: cannot read manifest {args.manifest}: {exc}", file=sys.stderr)
        return 1

    invite_url = manifest.get("invite_url") or (
        "https://discord.com/api/oauth2/authorize?"
        f"client_id={manifest.get('application_id', '')}&permissions=8&scope=bot%20applications.commands"
    )

    client = DiscordAPI(token, dry_run=args.dry_run)
    try:
        me = client.request("GET", "/users/@me")
    except DiscordError as exc:
        print(f"ERROR: authentication failed: {exc}", file=sys.stderr)
        return 1
    print(f"Bot: {me.get('username')} (id {me.get('id')})")

    try:
        guilds = client.request("GET", "/users/@me/guilds") or []
    except DiscordError as exc:
        print(f"ERROR: cannot list guilds: {exc}", file=sys.stderr)
        return 1
    print(f"Bot is in {len(guilds)} guild(s).")

    env_gid = os.environ.get("DISCORD_GUILD_ID", "").strip()
    guild_entry = None
    if env_gid:
        guild_entry = next((g for g in guilds if str(g.get("id")) == env_gid), None)
        if guild_entry is None:
            print(
                f"ERROR: bot is not a member of DISCORD_GUILD_ID={env_gid}.",
                file=sys.stderr,
            )
            print(f"Invite the bot: {invite_url}", file=sys.stderr)
            return 1
    elif len(guilds) == 0:
        print("NEEDS HUMAN: the bot is not in any Discord server yet.")
        print("Invite the bot to the LibreSchedule server with this URL, then re-run this script:")
        print(invite_url)
        return 0
    elif len(guilds) == 1:
        guild_entry = guilds[0]
    else:
        wanted = str(manifest.get("guild_name", "LibreSchedule")).lower()
        matches = [g for g in guilds if (g.get("name") or "").lower() == wanted]
        if len(matches) == 1:
            guild_entry = matches[0]
        else:
            print(
                "ERROR: the bot is in multiple guilds and none uniquely matches "
                f"{manifest.get('guild_name', 'LibreSchedule')!r}.",
                file=sys.stderr,
            )
            for g in guilds:
                print(f"  - {g.get('name')} (id {g.get('id')})", file=sys.stderr)
            print("Set DISCORD_GUILD_ID to the guild id to use and re-run.", file=sys.stderr)
            return 2

    perms = int(guild_entry.get("permissions") or 0)
    required_names = manifest.get("required_setup_permissions", [])
    required_bits = bits(required_names)
    if not (perms & PERMISSIONS["ADMINISTRATOR"]) and (perms & required_bits) != required_bits:
        missing = [n for n in required_names if not (perms & PERMISSIONS[n])]
        print(
            "NEEDS HUMAN: the bot lacks required permissions in this guild: "
            + ", ".join(missing or ["ADMINISTRATOR"])
        )
        print("Re-invite the bot with the Administrator permission using this URL:")
        print(invite_url)
        return 1

    if args.dry_run:
        print("DRY RUN: no changes will be made to Discord and no state will be written.")

    try:
        result = run(manifest, client, guild_entry, args.dry_run)
    except ValueError as exc:
        print(f"ERROR: invalid manifest: {exc}", file=sys.stderr)
        return 1

    print_summary(result, args.dry_run)

    if not args.dry_run and result.get("guild_id"):
        previous = {}
        if STATE_PATH.exists():
            try:
                parsed = json.loads(STATE_PATH.read_text(encoding="utf-8"))
                if isinstance(parsed, dict) and str(parsed.get("guild_id")) == str(result["guild_id"]):
                    previous = parsed
            except (OSError, ValueError):
                previous = {}
        state = {
            "guild_id": result["guild_id"],
            "guild_name": result["guild_name"],
            "applied_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "counts": result["stats"],
            "invite_url": result["invite_url"] or previous.get("invite_url"),
            "webhook_url": result["webhook_url"] or previous.get("webhook_url"),
            "start_here_message_id": result["start_here_message_id"]
            or previous.get("start_here_message_id"),
            "warnings": result["warnings"],
            "failures": result["failures"],
        }
        try:
            write_state(state)
            print(f"State written to {STATE_PATH} (mode 600; contains secrets, never commit).")
        except OSError as exc:
            print(f"ERROR: could not write state file: {exc}", file=sys.stderr)
            return 1

    return 1 if result["failures"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)
