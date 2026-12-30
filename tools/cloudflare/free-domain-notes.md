# Free subdomain options (NS delegation to Cloudflare)

Probe date: 2026-12-30. Account `ca3145b3879c06fb2523f84644182f89` still had **0 zones**.
The API token **cannot create zones**: `POST /zones` returned HTTP 403, code 0,
`Requires permission "com.cloudflare.api.account.zone.create"`. (`POST /accounts/<id>/zones`
returned HTTP 404 "No route for that URI" — wrong endpoint.) No state was changed.
**Owner must add the zone in the Cloudflare dashboard** (Websites -> Add a domain ->
enter name -> Free plan -> skip DNS records -> copy the 2 assigned nameservers).

| Candidate | Registry | Availability | NS allowed? | Notes |
|---|---|---|---|---|
| `libreschedule.is-a.dev` (`libresched`, `libre-schedule`, `schedlibre`, `libreschedule-app` too) | is-a.dev | Free (all 5 `domains/<name>.json` = HTTP 404) | Schema yes, policy restrictive | FAQ: NS only case-by-case when other records are insufficient; **not** for self-hosting/convenience or DNS providers like Cloudflare. PR review 24-72h (up to 2 weeks). |
| `libreschedule.js.org` | js.org | Free (not in `cnames_active.js`) | **No** (CNAME only) | CNAME/HTTP hosting only; site must be JS-ecosystem related. |
| `libreschedule.us.kg` / `libreschedule.dpdns.org` | DigitalPlat FreeDomain | Not checkable without login (dashboard behind challenge); 1 free domain/account | **Yes** (its whole model) | Dashboard account -> Register -> Check availability -> enter Cloudflare NS. Docs use Cloudflare as the example. |
| `libreschedule.eu.org` | eu.org | Unverified (no public checker) | Yes (own NS) | Account at nic.eu.org, configure NS first, submit request, human email validation "a few days". |

**Recommended pick:** **DigitalPlat** (`dpdns.org` or `us.kg`) — it exists specifically to
delegate a free domain to external NS such as Cloudflare. is-a.dev is free but its FAQ
explicitly discourages NS for Cloudflare/self-hosting, so approval is unlikely.

## is-a.dev schema (confirmed)
Schema from docs.is-a.dev/domain-structure: `owner` (required; `username`, plus contact per
PR template) and `records` (required). Supported records include
`"NS": ["ns1.example.com", "ns2.example.com"]` (hostnames; array; cannot be combined with
any other record except `DS`). Hyphens are allowed (not consecutive, e.g. `libre-schedule`).

`domains/libreschedule.json` (NS placeholders — fill from the Cloudflare dashboard):
```json
{
  "owner": {
    "username": "<your-github-username>",
    "email": "srinu1354@gmail.com"
  },
  "records": {
    "NS": ["<cloudflare-ns-1>", "<cloudflare-ns-2>"]
  }
}
```

### is-a.dev PR steps (only if using is-a.dev)
1. Fork `https://github.com/is-a-dev/register`; add `domains/libreschedule.json` above on a branch.
2. Open a PR against `main` titled `Add libreschedule.is-a.dev` (or similar).
3. Keep `.github/PULL_REQUEST_TEMPLATE.md` intact; tick every checkbox `[x]`; put the
   project site link between `WEBSITE_PREVIEW_START/END`; in `WEBSITE_PURPOSE_START/END`
   describe LibreSchedule and explicitly request **NS delegation to Cloudflare** (required
   for Cloudflare Tunnels/DNS); note self-hosting policy risk. Website must be live and non-commercial.
4. Wait for maintainer review; merge publishes records within minutes.

## After delegation (either registry)
1. In Cloudflare dashboard: Websites -> Add a domain -> `<name>` -> Free -> copy the 2 assigned NS.
2. Give those NS to the registry (DigitalPlat registration form, or is-a.dev `records.NS`).
3. Check `dig NS <name>`; wait until the Cloudflare zone status is **active** (DNS propagation).
4. From repo root: `CLOUDFLARE_API_TOKEN=... python3 tools/cloudflare/setup.py --zone-name <name>`
   (see `tools/cloudflare/README.md`; current token lacks Zone:Create, so the zone must be
   created in the dashboard first; script will manage tunnels, DNS, and QA Access).
