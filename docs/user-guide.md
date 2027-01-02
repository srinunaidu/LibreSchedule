# User guide (Employee Self-Service / ESS)

This guide is for associates using LibreSchedule through a web browser on a
desktop, tablet, or phone. Your access is limited to your own data and the
published schedule; drafts and other employees' records are not visible.

## Signing in

1. Open the LibreSchedule URL provided by your administrator (for example
   `http://libreschedule.lan:8080` on the LAN, or your company `https://` URL).
2. Sign in with your work email and password (or use the one-time invite/reset
   link your administrator gave you to set your first password).
3. If your account was created by an Admin or by import, you must change your
   password at first sign-in before using the app. Use a passphrase of at least
   12 characters (no forced symbol/number rules; avoid common passwords).
4. Forgot your password? Use **Forgot password** if your administrator has
   configured email; otherwise ask an Admin to reset it. Reset/invite links are
   single-use and expire.

## My schedule

**My schedule** shows your published assignments only (drafts and unpublished
changes never appear):

- Week and month views, upcoming shifts, and badges for new or changed
  schedules.
- Each shift shows date, local start/end time (in your site's timezone), shift
  name, and team/location details.
- Notifications tell you when a schedule is published or a published shift
  changes. Times follow your site's timezone, including daylight-saving changes.
- If no schedule is shown yet, your planner has not published one for that
  period.

## Availability

Under **My availability** you can tell your scheduler when you can and cannot
work:

- Weekly rules by weekday (available/unavailable with optional time windows).
- Date-specific exceptions (for example a single unavailable day or a different
  window that week).
- Changes are reviewed by scheduling rules when the next schedule is generated;
  they do not edit a published schedule directly. You may see your request under
  availability changes for planner review where enabled.

## Time-off

Under **Time-off**:

- Submit a request: choose type (for example Vacation or Sick), start/end dates,
  and full day or half-day (AM/PM) where supported, plus an optional note.
- Track status: submitted/pending, approved, declined (with reason), or
  cancelled. Approved time-off is respected by the schedule solver and appears in
  reports.
- You can cancel your own pending request where allowed; an Admin can cancel
  approved time-off. You receive a notification when a request is decided.
- Do not use time-off for swapping a single shift — use Swaps instead.

## Swaps, giveaways, and open shifts

Under **Swaps** / **Open shifts** (when enabled by your administrator):

- **Swap**: offer one of your published shifts to a colleague and pick a target
  shift/colleague. The colleague accepts or declines, then an Analyst/Admin
  approves. Approval creates a new draft schedule version; your published
  schedule changes only after the planner publishes it.
- **Giveaway**: offer a shift to the open pool/colleague; the planner approves
  and republishes.
- **Open shifts**: claim an unassigned shift from the open-shift list. Claims
  follow the same review/approval path and are checked against availability,
  skills, and time-off.
- You can withdraw a pending request. Every state change notifies you in-app
  (and by email if SMTP is configured).

## Notifications

**Notifications** shows in-app messages such as schedule published/changed,
time-off decisions, swap updates, shift reminders, and report-ready notices.
Unread counts refresh automatically (polling); open an item to mark it read.
No push notifications are sent.

## Profile and account

**Profile** shows your name, email, team/site/role, and linked employee record.
Use **Change password** to update your password (current + new password). Contact
an Admin to change your email, role, or team/site association; those changes are
audited. Keep your password private — administrators never ask you to share it.

## Installing on a phone or desktop (PWA)

LibreSchedule is a Progressive Web App (PWA):

- In Chrome/Edge/Safari you can **Install app / Add to Home Screen** from the
  browser menu. It opens standalone with the app icon and theme color.
- A service worker caches static assets (HTML/JS/CSS/icons) after the first
  visit. HTML navigations are network-first with a cached fallback; static
  assets are cache-first.
- **Offline limitations:** API calls, `/health*`, and `/ready*` are never
  cached. You may see the cached app shell briefly without connectivity, but
  schedules, forms, and all data require a working connection. Nothing is
  queued for later submission while offline.
- Service worker registration runs in production builds only. Clearing site data
  or using a private window removes the cached shell.
- There is no native iOS/Android app; the mobile browser/PWA is the supported
  mobile experience.

## Privacy and accessibility

- LibreSchedule has no telemetry or usage tracking. Outbound traffic is limited
  to the version-only update check (can be disabled by your administrator) and
  optional features they configure (SMTP email, analytics on the public portal,
  optional host updater).
- The interface supports keyboard navigation, visible focus, labelled controls,
  and responsive layouts for phones. If you use a screen reader or need
  high-contrast/zoom settings, report gaps to your administrator.

## Getting help

- Schedule/shift issue: contact your planner (Analyst/Admin) — include the date,
  site, and shift.
- Sign-in/account issue: an Admin can reset your password or reissue an invite
  link.
- System outage: your administrator can check `/healthz` and `/readyz` and the
  System status page; see [runbook.md](runbook.md) for operators.
