# Discord server setup

Idempotent setup for the LibreSchedule Discord server, driven by
[`manifest.json`](manifest.json). Python 3 standard library only; no
dependencies to install.

## Run

```bash
# Preview what would change (read-only; no state written)
DISCORD_BOT_TOKEN='<bot token>' python3 tools/discord-setup/setup.py --dry-run

# Apply
DISCORD_BOT_TOKEN='<bot token>' python3 tools/discord-setup/setup.py
```

Re-running is safe: existing roles, categories, channels, permission
overwrites, webhook, invite, start-here message, welcome screen, and
onboarding are matched and only patched when they differ from the manifest.
**The script never deletes anything and never registers slash commands.**
It also never enables the Community feature.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `DISCORD_BOT_TOKEN` | yes | Bot token. Read from the environment only; never written to disk or printed (including in errors). |
| `DISCORD_GUILD_ID` | no | Target guild id. Required only when the bot is in several servers and none is uniquely named `LibreSchedule`. |

The token must never be passed on the command line, committed, or pasted into
chat/logs. If a token is ever exposed, rotate it immediately in the Discord
Developer Portal.

## What it does

1. Checks the bot identity (`GET /users/@me`).
2. Lists the bot's guilds (`GET /users/@me/guilds`):
   - 0 guilds → prints `NEEDS HUMAN` and the invite URL, exits 0.
   - 1 guild → uses it.
   - more → uses the exact case-insensitive name `LibreSchedule`; otherwise
     prints the guild names/ids and exits non-zero asking for `DISCORD_GUILD_ID`.
3. Checks the bot has Administrator or the needed setup permissions
   (`MANAGE_CHANNELS`, `MANAGE_ROLES`, `MANAGE_GUILD`, `MANAGE_WEBHOOKS`,
   `CREATE_INSTANT_INVITE`). If not, prints the invite URL and exits non-zero.
4. Applies the manifest (see below), creating what is missing and patching
   only what differs.
5. Writes `tools/discord-setup/.state.json` (mode `600`) with guild info,
   created/updated counts, invite URL, webhook URL, and start-here message id.
   The summary printed to stdout omits the webhook URL and never includes the
   token.

### Resources in `manifest.json`

- **Roles:** `Maintainer` (Administrator, red, hoisted), `Module Champion`
  (purple, hoisted), `Tester` (blue), `Contributor` (teal), `Member` (grey).
- **Categories and channels:**
  - `START HERE`: `#start-here`, `#announcements`, `#releases` (read-only for
    `@everyone`; `Maintainer` can send).
  - `COMMUNITY`: `#general`, `#feature-ideas` (forum), `#domain-questions`
    (forum), `#design-reviews` (forum; only `Maintainer` and
    `Module Champion` create posts, everyone can reply), `#bugs-found` (forum),
    `#off-topic`. Forums `#feature-ideas` and `#domain-questions` get tags:
    forecasting, scheduling, ess, reporting, insights, import, admin, deploy,
    other.
  - `DEV`: `#dev` (read-only for `@everyone`; `Maintainer`, `Module Champion`,
    `Contributor` can send) with a `GitHub` webhook.
  - `OPS` (private): `#bot-log` (denied to `@everyone`; `Maintainer` only).
  - `VOICE`: `Design Review`, `Weekly Demo` (view + connect for `@everyone`).
- **Welcome screen:** enabled, with `#start-here`, `#feature-ideas`, and
  `#domain-questions`.
- **`#start-here` seed message:** posted only when the channel has no messages
  yet.
- **Invite:** a permanent invite (`max_age: 0`, `max_uses: 0`) on `#general`;
  an existing permanent invite on that channel is reused on re-runs.
- **Onboarding (best-effort):** only attempted when the guild has the
  `COMMUNITY` feature. Configures the default channels and a "What's your
  role?" prompt bound to the five roles. If Discord rejects it, the script
  records a warning and continues; finish it in Server Settings → Onboarding.

### Notes and limitations

- Forum channels, the welcome screen, and onboarding generally require
  **Community** to be enabled in Server Settings. The script does not enable
  Community via the API; enable it manually and re-run if those steps warn.
- `#design-reviews` denies `SEND_MESSAGES` and `CREATE_PUBLIC_THREADS` for
  `@everyone` and allows them for `Maintainer` and `Module Champion` (forum
  posts require `SEND_MESSAGES`; replies require `SEND_MESSAGES_IN_THREADS`,
  which everyone keeps).
- Nothing is deleted: extra channels/roles/tags/overwrites created by hand are
  left alone.
- If the bot is in multiple guilds with the same name or you need a specific
  server, set `DISCORD_GUILD_ID`.

## Secrets and state

- `tools/discord-setup/.state.json` holds the **webhook URL** (a secret) and is
  excluded via `.gitignore` (`tools/discord-setup/.state*`). Never commit it.
- The file is written with mode `600`.
- The webhook URL is intentionally not printed; read it from `.state.json` or
  from the `#dev` channel's Integrations settings when configuring GitHub.
- The invite URL is not a secret and is printed in the summary.
- The bot token must only ever be provided through `DISCORD_BOT_TOKEN`; the
  script never writes it anywhere and never prints it.
