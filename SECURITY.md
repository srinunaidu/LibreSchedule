# Security Policy

LibreSchedule is pre-alpha software. Security reports are welcome, and we ask for coordinated disclosure.

## Reporting a vulnerability

**Do not open a public issue, pull request, or discussion for a suspected vulnerability.**

Report privately using GitHub Security Advisories:

1. Go to the [LibreSchedule repository](https://github.com/srinunaidu/LibreSchedule).
2. Open the **Security** tab.
3. Choose **Report a vulnerability**.
4. Submit the advisory with the details below.

Maintainers must have **Private vulnerability reporting** enabled in the repository settings for this route to be available.

Please include:

- The version, tag, or commit you tested.
- The affected component or endpoint.
- Reproduction steps, a proof of concept, or the exact conditions required.
- The impact you believe it has.
- Any suggested mitigation or fix, if you have one.

Use test data. Do not include real personal data, production secrets, tokens, or credentials in the report. If a real credential was exposed, revoke or rotate it out of band as well as reporting it.

## What to expect

- We aim to acknowledge reports on a **best-effort basis within 5 working days**.
- We will investigate, ask follow-up questions if needed, and coordinate disclosure with you.
- Please allow time for a fix before publishing details.

This is a volunteer open-source project; the response target is a best-effort goal, not a contractual SLA.

## Supported versions

| Version | Supported |
|---|---|
| Latest release | Yes |
| Older releases | No |

Only the latest release is supported. The project is **pre-1.0**: interfaces, data formats, and security controls may change between releases.

## Project security posture

- LibreSchedule/OpenSchedule does not include telemetry or analytics. The update check is version-only and does not send install data.
- The public portal (`openschedule.in`) may optionally enable a privacy-friendly analytics script behind a default-off build flag; the self-hosted product never loads it and sends no product telemetry. See [docs/marketing/06-measurement-and-kpis.md](docs/marketing/06-measurement-and-kpis.md).
- Reports about the project's dependencies should also follow the upstream project's security process where appropriate.
- For general bugs that are not security-sensitive, use the public bug report template.

## Scope and safe testing

Test only systems and data you own or have explicit permission to test. Do not access, modify, or exfiltrate data that is not yours.
