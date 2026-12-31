# SPDX-License-Identifier: Apache-2.0
"""Static tests for SMTP deployment wiring in compose and .env.example."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE_PATH = REPO_ROOT / "deploy" / "docker-compose.yml"
ENV_EXAMPLE_PATH = REPO_ROOT / ".env.example"

SMTP_DEFAULTS: dict[str, str] = {
    "SMTP_ENABLED": "true",
    "SMTP_HOST": "localhost",
    "SMTP_PORT": "587",
    "SMTP_USERNAME": "",
    "SMTP_PASSWORD": "",
    "SMTP_FROM": "noreply@example.invalid",
    "SMTP_TLS": "true",
    "SMTP_TIMEOUT_SECONDS": "10",
}

# Example values documented in .env.example (host uses a placeholder domain).
ENV_EXAMPLE_LINES: dict[str, str] = {
    **SMTP_DEFAULTS,
    "SMTP_HOST": "smtp.example.invalid",
}

SMTP_INTERPOLATION_RE = re.compile(r"^\$\{(SMTP_[A-Z_]+):-([^}]*)\}$")


def _load_compose() -> dict[str, Any]:
    data = yaml.safe_load(COMPOSE_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    assert isinstance(data.get("services"), dict)
    return data


def _env_mapping(service: dict[str, Any]) -> dict[str, Any]:
    env = service.get("environment")
    if env is None:
        return {}
    if isinstance(env, list):
        result: dict[str, Any] = {}
        for item in env:
            key, _, value = str(item).partition("=")
            result[key] = value
        return result
    assert isinstance(env, dict), "environment must be a mapping"
    return env


def _smtp_lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if "SMTP_" in line]


def test_ac1_api_environment_has_all_eight_smtp_keys() -> None:
    services = _load_compose()["services"]
    api_env = _env_mapping(services["api"])
    for key in SMTP_DEFAULTS:
        assert key in api_env, f"missing {key} in api.environment"


def test_ac2_ac3_api_smtp_values_are_interpolated_settings_defaults() -> None:
    services = _load_compose()["services"]
    api_env = _env_mapping(services["api"])
    smtp_keys = {k for k in api_env if str(k).startswith("SMTP_")}
    assert smtp_keys == set(SMTP_DEFAULTS)

    for key, default in SMTP_DEFAULTS.items():
        value = api_env[key]
        assert isinstance(value, str), f"{key} must be a string interpolation"
        assert ":?" not in value, f"{key} must not require the variable"
        match = SMTP_INTERPOLATION_RE.fullmatch(value)
        assert match is not None, f"{key} value {value!r} is not ${{VAR:-default}}"
        assert match.group(1) == key, f"{key} interpolates {match.group(1)}"
        assert match.group(2) == default, (
            f"{key} default {match.group(2)!r} != Settings default {default!r}"
        )


def test_ac4_non_api_services_have_no_smtp_keys() -> None:
    services = _load_compose()["services"]
    for name in ("postgres", "migrate", "worker", "web"):
        env = _env_mapping(services[name])
        smtp_keys = sorted(k for k in env if str(k).startswith("SMTP_"))
        assert not smtp_keys, f"{name} must not receive SMTP vars: {smtp_keys}"


def test_ac5_env_example_has_commented_optional_smtp_section() -> None:
    text = ENV_EXAMPLE_PATH.read_text(encoding="utf-8")
    lines = text.splitlines()

    # No uncommented SMTP assignment anywhere.
    for line in lines:
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        assert not re.match(r"^SMTP_[A-Z_]+\s*=", stripped), (
            f"uncommented SMTP assignment: {line!r}"
        )

    # Every SMTP occurrence must be on a commented line.
    smtp_lines = _smtp_lines(text)
    assert smtp_lines, ".env.example must document SMTP variables"
    assert all(line.lstrip().startswith("#") for line in smtp_lines)

    # The optional SMTP section heading is present.
    assert re.search(
        r"^# --- SMTP \(optional: .*no-op until a real host and from-address are set\) ---$",
        text,
        flags=re.MULTILINE,
    )

    # All eight variables are documented as commented assignments with defaults.
    for key, expected in ENV_EXAMPLE_LINES.items():
        pattern = re.compile(
            rf"^#\s*{re.escape(key)}={re.escape(expected)}\s*$", re.MULTILINE
        )
        assert pattern.search(text), f"missing commented example for {key}"

    # Isolate the SMTP section (from its heading to the next section heading).
    section_lines: list[str] = []
    in_smtp_section = False
    for line in lines:
        if line.startswith("# --- SMTP "):
            in_smtp_section = True
        elif in_smtp_section and line.startswith("# --- "):
            break
        if in_smtp_section:
            section_lines.append(line)
    assert section_lines, "missing SMTP section"

    # The password secret-handling warning must be present verbatim.
    assert (
        "# SMTP_PASSWORD: secret if set; never commit a real password to the repository."
        in section_lines
    )

    def _allowed_host(host: str) -> bool:
        host = host.rstrip(".,;:").lower()
        return (
            host == "localhost"
            or host == "example.invalid"
            or host.endswith(".example.invalid")
        )

    # Every SMTP assignment in the section must use placeholder/empty values.
    for line in section_lines:
        body = line.lstrip("#").strip()
        match = re.match(r"^(SMTP_[A-Z_]+)=(.*)$", body)
        if match is None:
            continue
        key, value = match.group(1), match.group(2).strip()
        if key == "SMTP_HOST":
            assert value == "" or _allowed_host(value), (
                f"non-placeholder SMTP_HOST in .env.example: {value!r}"
            )
        elif key == "SMTP_FROM":
            if value:
                local, sep, domain = value.rpartition("@")
                assert sep and local and _allowed_host(domain), (
                    f"non-placeholder SMTP_FROM in .env.example: {value!r}"
                )
        elif key in ("SMTP_USERNAME", "SMTP_PASSWORD"):
            assert value == "", f"{key} must not have a value in .env.example"

    # Scan the whole SMTP section (including prose comments) for any
    # hostname/address-looking token that is not an allowed placeholder.
    section = "\n".join(section_lines)
    email_re = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
    hostname_re = re.compile(
        r"\b(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}\b"
    )
    url_re = re.compile(r"https?://([^/\s)]+)")
    ipv4_re = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")

    for domain in email_re.findall(section):
        assert _allowed_host(domain), f"non-placeholder email domain: {domain!r}"
    for host in hostname_re.findall(section):
        assert _allowed_host(host), f"non-placeholder hostname: {host!r}"
    for netloc in url_re.findall(section):
        host = netloc.rsplit("@", 1)[-1].split(":", 1)[0]
        assert _allowed_host(host), f"non-placeholder URL host: {host!r}"
    for ip in ipv4_re.findall(section):
        assert ip == "127.0.0.1", f"non-loopback IP address in SMTP section: {ip!r}"
