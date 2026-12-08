# Event Registration & Call for Speakers Backend — Design

**Date:** 2026-12-08
**Size:** Medium (first backend for the site; estimated 2–3 weeks)
**Branch:** `feature/dynamic_changes`
**Environment:** local development only. Hosting is decided after the app has been tested on dev (see "Before going live").

## Intent

Today the two forms on the site don't store anything. The Call for Speakers form opens the visitor's own mail app (`CallForSpeakersView.vue`), and events show a `registrationUrl` that is usually `null`. Nothing is saved or tracked, and many proposals are probably never sent.

This design adds a small backend so that:

- people can **register for an event** and **submit a talk proposal** from the site;
- **moderators and admins** can see and act on them from a dashboard inside the same Vue app;
- people only receive email they asked for, and can **unsubscribe** with one click;
- **nobody can use these forms to phish others** with CppIndia's name.

The rest of the site stays static, exactly as it is now.

## Goals

1. **Registration form** for any event in `events.json`: saved in Postgres, email-verified, with a confirmation email and a cancel link.
2. **Call for Speakers form**: saved in Postgres, email-verified, with a confirmation email and a withdraw link.
3. **Three roles**: `user` (the public, no account), `moderator`, `admin`. Only moderators and admins log in.
4. **Dashboard** at `/dashboard` in the existing Vue app, with different pages per role.
5. **Email** through one transactional provider, with SPF, DKIM and DMARC, fixed templates, and a working unsubscribe for non-required mail.
6. **Audit log** of every staff action.

## Non-goals (for this version)

- Public user accounts, profiles or a "my registrations" page.
- Logging in with Discord, GitHub or Google for the public.
- Waitlists, QR check-in, payments, certificates.
- Blind review, reviewer scoring, conflict-of-interest rules.
- Discord bot or role syncing.
- Moving talks, speakers or sponsors from JSON into the database.
- Editing a proposal after submitting it (withdraw and resubmit instead).
- Automatic scheduled reminders (an admin presses "Send reminder").
- A form for the Contact page.

## Anti-goals (things this must never do)

- Send an email to an address whose owner hasn't confirmed it, apart from the single verification email.
- Put text or links typed by a member of the public into an email sent to someone who hasn't verified the address.
- Show registrant or speaker email addresses to the public, or to moderators.
- Rely on Vue route guards for security. The API decides every permission.
- Break the static site when the API is down.

## Decided

| Topic | Decision |
|---|---|
| Admin panel | Inside the same Vue app at `/dashboard`; contents depend on role. Loaded as a separate chunk so public visitors never download it. |
| Scope of dynamic pages | Only the two forms, the token-link pages (verify, cancel, withdraw, unsubscribe) and the dashboard. Everything else stays static JSON. |
| Public users | No accounts. They prove they own their email by clicking a link. |
| Staff login | Email + password (argon2) + **mandatory TOTP two-factor** for moderators and admins. |
| Sessions | Server-side session row plus an **httpOnly, Secure, SameSite=Lax cookie**, and a CSRF token header. No JWT in browser storage. |
| Roles | Three fixed roles, mapped to permissions **in code**, checked on every endpoint. |
| Event data | `events.json` stays the source for event content. The database stores only the **registration settings** for an event, keyed by the same `id`. |
| Backend stack | Python 3.12, FastAPI, SQLAlchemy 2 (async, psycopg 3), Alembic, PostgreSQL 16+, Pydantic v2, pytest. |
| Email sending | Sent **after** the database commit, through one `EmailSender` interface. Announcements are sent in a background task. |
| Unsubscribe | Signed link plus `List-Unsubscribe` / `List-Unsubscribe-Post` headers. Required emails can't be unsubscribed from. |
| Hosting | **Not now.** Everything runs locally with Docker Compose. Nothing in this design depends on a particular host. |
| Email in dev | **Mailpit**, a local mail catcher with a web inbox. No real email leaves the machine. |

## Deferred until hosting is chosen

These don't block building or testing on dev. They are listed under "Before going live".

| Question | Current leaning |
|---|---|
| Where to host the API and database | A small VPS running Docker Compose, or a managed platform |
| Production domain | Site on `cppindia.co.in`, API on `api.cppindia.co.in` (needed for the login cookie to work across the two) |
| Email provider | Resend or Amazon SES; the code only needs a new `EmailSender` implementation |

## Architecture

### Development (now)

```
Browser ──► http://localhost:5173  (Vite dev server, npm run dev)
               ├─ public pages (unchanged, from JSON)
               ├─ /events/:id/register, /call-for-speakers   (forms)
               ├─ /verify, /cancel, /withdraw, /unsubscribe  (token pages)
               ├─ /dashboard/**                              (staff only)
               └─ /api/** ──Vite proxy──► http://api:8000  (FastAPI, uvicorn --reload)
                                              ├─ postgres:5432
                                              └─ mailpit:1025 (SMTP)

http://localhost:8025  Mailpit inbox (every email the app sends)
http://localhost:5050  pgAdmin (optional)
```

The Vite dev server **proxies `/api` to the API**, so the browser sees one origin. The session cookie then works without any CORS or cross-domain settings, which keeps dev simple and close to a same-domain production setup.

### Production (later, shape only)

The static site keeps deploying as today. The API, Postgres and an email provider go on whatever host is chosen. Either the site proxies `/api` (same as dev), or the API sits on a subdomain of the site's domain with CORS limited to the site. See "Before going live".

**One API process** is enough for this load. The in-memory rate limiter relies on it; moving to several processes means moving rate limits into Postgres or Redis first.

### Backend layout

```
backend/
  alembic.ini
  migrations/            # env.py imports every model explicitly
  config/default.json    # feature settings: limits, token lifetimes, allowed link domains
  src/
    main.py              # app, CORS, error handlers, routers
    settings.py          # env vars only: DB URL, secrets, provider keys, base URLs
    config.py            # reads config/default.json
    database.py
    common/              # errors, rate_limit, tokens (signing/hashing), text cleaning, logger
    auth/                # staff login, TOTP, sessions, CSRF, password reset, invites
    staff/               # staff users and roles (admin only)
    events/              # registration settings per event
    registrations/
    cfp/                 # CFP calls, proposals, notes, decisions
    email/               # sender, templates, preferences, unsubscribe, provider webhook
    announcements/
    audit/
    cli.py               # `python -m src.cli create-admin`
  tests/
```

The API follows these conventions (taken from `mrrd_certificate`'s experience):

- **Errors** always come back as `{"error": {"code": "...", "message": "..."}}`, including FastAPI's own 422 and unhandled 500 errors.
- **Settings vs config:** `settings.py` holds env vars (infrastructure and secrets); `config/default.json` holds feature policy. Never mix them.
- **Timestamps** are stored in UTC (`timestamptz`) and shown in IST by the frontend.
- **New models** must be imported in `migrations/env.py`, or Alembic autogenerate won't see them.

## Roles and permissions

Roles are a column on `staff_users`. Permissions are a fixed mapping in `src/auth/permissions.py`:

| Permission | Moderator | Admin |
|---|:-:|:-:|
| `proposal.view` (list and detail, speaker email hidden) | ✓ | ✓ |
| `proposal.note` (add internal notes) | ✓ | ✓ |
| `registration.view` (names and counts, emails hidden) | ✓ | ✓ |
| `proposal.decide` (set accepted, rejected, maybe) | | ✓ |
| `proposal.notify` (send decision emails) | | ✓ |
| `proposal.view_contact` (see speaker email) | | ✓ |
| `event.manage` (registration settings, send reminder) | | ✓ |
| `cfp.manage` (open, close, edit CFP calls) | | ✓ |
| `registration.export` (CSV with emails) | | ✓ |
| `announcement.send` | | ✓ |
| `staff.manage` (invite, deactivate, change role) | | ✓ |
| `audit.view` | | ✓ |

Rules:

- Every API route under `/api/v1/admin/**` declares `Depends(require_permission("..."))`. A test checks that **every** route in that prefix has a permission check, so a new route can't be added without one.
- An admin **cannot change their own role or deactivate themselves**, and the API refuses to remove the **last active admin**.
- Moderators cannot see or call anything under `staff.manage`.
- The first admin is created from the command line: `python -m src.cli create-admin --email ...`. There is no sign-up page for staff.

## Data model

All tables have a UUID primary key and `created_at`/`updated_at` (`timestamptz`) unless noted. Emails are stored **lower-cased and trimmed** in `email`, with a unique index where stated.

### `staff_users`

| Column | Type | Notes |
|---|---|---|
| email | text, unique | |
| name | text | |
| role | enum `moderator`, `admin` | |
| password_hash | text, nullable | null until the invite is accepted |
| totp_secret | text, nullable | encrypted with a key from settings |
| totp_enabled | bool | login refused until true |
| is_active | bool | |
| failed_logins | int | reset on success |
| locked_until | timestamptz, nullable | |
| last_login_at | timestamptz, nullable | |

### `staff_sessions`

| Column | Type | Notes |
|---|---|---|
| id_hash | text, PK | SHA-256 of the cookie value; the raw value is never stored |
| staff_user_id | FK | |
| csrf_token | text | |
| expires_at | timestamptz | 12 hours, sliding |
| ip, user_agent | text | for the "active sessions" list |
| revoked_at | timestamptz, nullable | |

Logging out, changing a password, resetting 2FA or deactivating a user revokes **all** their sessions.

### `events`

Registration settings only. `id` is the **same string** as the event's `id` in `events.json`.

| Column | Type | Notes |
|---|---|---|
| id | text, PK | e.g. `talk-2027-01-14-mahendra-garodi` |
| title | text | admin-entered, used in emails |
| starts_at | timestamptz | used in emails and the `.ics` invite |
| ends_at | timestamptz | |
| registration_opens_at | timestamptz, nullable | |
| registration_closes_at | timestamptz, nullable | defaults to `starts_at` |
| registration_enabled | bool | manual on/off switch |
| capacity | int, nullable | null = unlimited |
| join_url | text, nullable | only allowed domains (see Security) |
| location_text | text | e.g. "Online" |

### `registrations`

| Column | Type | Notes |
|---|---|---|
| event_id | FK → events | |
| email | text | |
| name | text | cleaned, max 80 |
| organisation | text, nullable | max 120 |
| experience_level | enum `student`, `beginner`, `intermediate`, `advanced`, nullable | |
| heard_from | text, nullable | max 120 |
| status | enum `pending_verification`, `confirmed`, `cancelled` | |
| coc_accepted_at | timestamptz | required |
| recording_consent | bool | |
| verified_at, cancelled_at | timestamptz, nullable | |
| submit_ip | inet | |

Unique index on `(event_id, email)` **where `status <> 'cancelled'`**, so someone who cancels can register again.

### `cfp_calls`

| Column | Type | Notes |
|---|---|---|
| slug | text, unique | e.g. `tech-talks` (always open), `cppindiacon-2027` |
| title | text | |
| opens_at, closes_at | timestamptz, nullable | null `closes_at` = rolling |
| is_enabled | bool | |
| max_per_email | int | default 3 |

### `proposals`

| Column | Type | Notes |
|---|---|---|
| cfp_call_id | FK | |
| email | text | |
| speaker_name | text | max 80 |
| title | text | max 150 |
| abstract | text | max 2000 |
| format | enum `talk_60`, `talk_30`, `lightning`, `workshop` | |
| level | enum `beginner`, `intermediate`, `advanced` | |
| bio | text | max 1000 |
| co_speakers | text, nullable | names only, max 200 |
| previous_talks_url | text, nullable | shown to staff as plain text, never in emails |
| topics | text[] | from the fixed list already in `CallForSpeakersView.vue` |
| status | enum `pending_verification`, `submitted`, `accepted`, `rejected`, `maybe`, `withdrawn` | |
| decision_notified_at | timestamptz, nullable | |
| coc_accepted_at | timestamptz | |
| recording_consent | bool | |
| submit_ip | inet | |

### `proposal_notes`

`proposal_id`, `staff_user_id`, `body` (max 2000). Internal only, never emailed.

### `email_tokens`

Single-use links sent by email.

| Column | Type | Notes |
|---|---|---|
| token_hash | text, unique | SHA-256 of a 32-byte random token |
| purpose | enum `verify_registration`, `verify_proposal`, `cancel_registration`, `withdraw_proposal`, `staff_invite`, `password_reset` | |
| target_id | uuid | the registration, proposal or staff user |
| email | text | |
| expires_at | timestamptz | verify 24h, invite 72h, reset 1h, cancel/withdraw until the event or CFP closes |
| used_at | timestamptz, nullable | |

Unsubscribe links are **not** stored here. They are HMAC-signed and never expire (see Unsubscribe).

### `email_preferences`

| Column | Type | Notes |
|---|---|---|
| email | text, unique | |
| announcements_opt_in | bool | default false |
| suppressed | bool | set on hard bounce or spam complaint; blocks **all** email except to staff |
| suppressed_reason | enum `bounce`, `complaint`, `manual`, nullable | |
| changed_via | enum `form`, `unsubscribe_link`, `one_click`, `admin`, `provider_webhook` | |
| changed_at | timestamptz | |

### `email_log`

`email`, `template`, `related_type`, `related_id`, `provider_message_id`, `status` (`queued`, `sent`, `failed`, `skipped_preference`, `skipped_suppressed`), `error`, `announcement_id` (nullable). Every send attempt writes a row, including skipped ones.

### `announcements`

`subject`, `body_text`, `created_by`, `sent_by`, `sent_at`, `recipient_count`, `status` (`draft`, `sending`, `sent`).

### `audit_log`

`staff_user_id` (nullable for system and failed logins), `action` (e.g. `login.failed`, `proposal.decide`, `staff.role_change`, `registration.export`), `target_type`, `target_id`, `details` (jsonb), `ip`, `created_at`. Insert-only; there is no update or delete endpoint.

### Data retention

- `pending_verification` registrations and proposals older than **48 hours** are deleted by a daily cleanup job (run from the API on startup and every 24 hours, or a cron in the container).
- Registrations are kept for **12 months** after the event, then deleted, keeping counts only.
- Proposals are kept until deleted on request.
- Deletion requests to `info@cppindia.co.in` are handled by an admin with the CLI command `python -m src.cli forget --email ...`, which deletes or anonymises every row for that email and logs it in the audit log.

## Flows

### 1. Event registration

1. The visitor opens `/events/:id/register` (linked from the Events page and the upcoming-talk card when registration is enabled).
2. The page calls `GET /api/v1/public/events/{id}/registration`, which returns `open`, `closed`, `full`, `not_started` or 404, plus the title and date.
   - `open`: the form is shown.
   - Anything else: a clear message. 404 or API unreachable falls back to the event's static `registrationUrl` if present, otherwise "Registration isn't available online. Email info@cppindia.co.in".
3. The visitor submits the form: name, email, organisation (optional), experience level (optional), how they heard (optional), **Code of Conduct** (required), **recording consent**, **"Email me about future CppIndia events"** (unticked by default).
4. The API checks the honeypot and rate limits, validates the input, and checks that the event is open.
   - **Same email already confirmed for this event:** response is still "Check your email". A "you're already registered" email is sent instead, so the form doesn't reveal who has registered.
   - **Same email pending:** a new verification email is sent (within the per-email limit).
   - **Otherwise:** a `pending_verification` row is created and the verification email is sent.
5. The page always shows: "Check your inbox to confirm your registration."
6. The verification email (no user-typed content) links to `/verify?t=...`. That page shows a **Confirm** button, which `POST`s the token. Opening the link alone does nothing, so link scanners can't confirm on someone's behalf.
7. On confirm, the API locks the event row (`SELECT ... FOR UPDATE`) and checks capacity.
   - **Space available:** status becomes `confirmed`, the confirmation email is sent with the `.ics` file and a cancel link, and the opt-in is saved to `email_preferences` if the box was ticked.
   - **Full:** the registration stays unconfirmed, the page says the event is full, and the row is deleted.
8. **Cancel:** the link opens `/cancel?t=...`, which shows a button; `POST` sets status `cancelled`.
9. **Reminder:** an admin presses "Send reminder" on the event. A fixed template is sent to all `confirmed` registrations and includes `join_url` if set. The button needs a confirmation step, shows the recipient count, and is logged in the audit log.

### 2. Call for Speakers

1. `/call-for-speakers` keeps its current content. The form now submits to `POST /api/v1/public/cfp/{slug}/proposals`. The page calls `GET /api/v1/public/cfp` to find open calls and shows a picker if more than one is open.
2. Fields as in the `proposals` table, plus Code of Conduct, recording consent and the announcements opt-in.
3. Checks are the same as for registration, plus `max_per_email` per CFP call (counting non-withdrawn proposals).
4. Verification works like registration: confirming sets status `submitted` and sends "We received your proposal" with a withdraw link.
5. Moderators see submitted proposals in the dashboard and add notes.
6. An admin sets each proposal to `accepted`, `rejected` or `maybe`. **Setting a status sends nothing.**
7. An admin selects proposals and presses "Send decision emails". This sends a fixed accepted or rejected template to each selected proposal not yet notified, sets `decision_notified_at`, and records it in the audit log.
8. **Withdraw:** the link goes to `/withdraw?t=...`, a button, then `POST`, which sets status `withdrawn`. Allowed until the CFP closes or a decision has been sent.
9. Accepted talks are added to `events.json` / `speakers.json` **by hand**, as now.

### 3. Staff login

1. `/dashboard/login`: email and password, then a 6-digit TOTP code.
2. 5 failed attempts lock the account for 15 minutes, and failures are also rate-limited per IP. Every attempt, successful or failed, goes into the audit log.
3. Success creates a `staff_sessions` row, sets the `cppindia_session` cookie (httpOnly, SameSite=Lax, host-only, path `/api`) and returns the CSRF token in the response body. The cookie's `Secure` flag comes from the `COOKIE_SECURE` setting: `false` on dev (plain `http://localhost`, which Safari otherwise rejects), and the API **refuses to start** with `COOKIE_SECURE=false` unless `ENVIRONMENT=dev`. The SPA keeps the CSRF token in memory and sends it as `X-CSRF-Token` on every state-changing request.
4. **Invite:** an admin enters an email and role. The invite email links to `/dashboard/accept-invite?t=...`, where the person sets a password and scans a TOTP QR code. The account works only after the first valid TOTP code.
5. **Password reset:** request by email (the response is the same whether or not the email exists). The 1-hour link lets them set a password, and every session is revoked.
6. **Lost 2FA device:** another admin resets it, which clears TOTP and revokes sessions; the person goes through invite-style enrolment again. There are no backup codes in this version.

### 4. Unsubscribe

Rules for which emails can be unsubscribed from:

| Template | Type | Unsubscribe link |
|---|---|---|
| verify registration / proposal | required | no |
| registration confirmed, proposal received, already registered | required | no |
| decision (accepted / rejected) | required | no |
| event reminder | event-specific | "Cancel registration" link instead |
| announcement | optional | **yes**, plus headers |
| staff invite, password reset | required | no |

1. Announcement emails include a footer link `{SITE_BASE_URL}/unsubscribe?t=<token>` (on dev, `http://localhost:5173/unsubscribe?t=...`). The token is `base64url(email + "|" + purpose)` plus an HMAC-SHA256 signature using a separate secret, `UNSUBSCRIBE_SECRET`.
2. Headers on the same emails:
   ```
   List-Unsubscribe: <{API_BASE_URL}/api/v1/public/unsubscribe/one-click?t=...>
   List-Unsubscribe-Post: List-Unsubscribe=One-Click
   ```
   On dev, Mailpit shows these headers so they can be checked; Gmail's own unsubscribe button can only be checked after going live.
3. `/unsubscribe?t=...` shows the masked address (`ja***@gmail.com`) and an **Unsubscribe** button, then `POST`s.
4. `POST /api/v1/public/unsubscribe/one-click` (the email client's button) unsubscribes immediately and returns `200` with no body.
5. Both set `announcements_opt_in = false` and record `changed_via`. Unsubscribing twice is harmless and gets the same result.
6. **Opting back in** only happens through a form checkbox that is ticked again.
7. The provider's webhook (`POST /api/v1/webhooks/email`, signature checked) sets `suppressed = true` on a hard bounce or spam complaint. **Built when the provider is chosen.** On dev, an admin can mark an address as suppressed by hand (`changed_via = admin`) to test that sends are skipped.
8. **Every** send goes through `EmailSender.send()`, which checks `email_preferences` first and writes `skipped_*` to `email_log` instead of sending. No other code path talks to the provider.

### 5. Announcements (admin)

1. The admin writes a subject (max 120) and plain-text body (max 5,000). Links in the body are allowed only to the domains in the link allowlist; others are rejected when saving.
2. **Preview**, then **Send test to myself**, then **Send**. Send shows the recipient count and requires typing `SEND`.
3. Recipients are everyone with `announcements_opt_in = true AND suppressed = false`.
4. Sending runs as a background task in batches (e.g. 50 per batch, a short pause between batches). Each recipient gets a `queued` row in `email_log` before sending, so a restart can resume with only the unsent rows.
5. The send is recorded in the audit log with the recipient count.

## API

All paths are under `/api/v1`. Public endpoints are rate-limited. Admin endpoints need a session, a CSRF header for non-GET requests, and the listed permission.

**Public**

| Method & path | Purpose |
|---|---|
| `GET /public/events/{id}/registration` | registration status for the form |
| `POST /public/events/{id}/registrations` | submit registration |
| `GET /public/cfp` | open CFP calls |
| `POST /public/cfp/{slug}/proposals` | submit proposal |
| `POST /public/verify` | `{token}` → confirm registration or proposal |
| `POST /public/registrations/cancel` | `{token}` |
| `POST /public/proposals/withdraw` | `{token}` |
| `GET /public/unsubscribe?t=` | masked email and current state, for the page |
| `POST /public/unsubscribe` | `{token}` from the page |
| `POST /public/unsubscribe/one-click?t=` | email client one-click |
| `POST /webhooks/email` | provider bounce/complaint (signature checked) |

**Auth**

`POST /auth/login`, `POST /auth/totp`, `POST /auth/logout`, `GET /auth/me` (returns name, role and permissions), `POST /auth/password-reset/request`, `POST /auth/password-reset/confirm`, `POST /auth/invite/accept`, `GET /auth/sessions`, `DELETE /auth/sessions/{id}`.

**Admin** (permission in brackets)

| Method & path | Permission |
|---|---|
| `GET /admin/proposals?cfp=&status=` | `proposal.view` |
| `GET /admin/proposals/{id}` | `proposal.view` (email included only with `proposal.view_contact`) |
| `POST /admin/proposals/{id}/notes` | `proposal.note` |
| `PATCH /admin/proposals/{id}` `{status}` | `proposal.decide` |
| `POST /admin/proposals/notify` `{ids}` | `proposal.notify` |
| `GET /admin/events`, `GET /admin/events/{id}/registrations` | `registration.view` |
| `PUT /admin/events/{id}` | `event.manage` |
| `POST /admin/events/{id}/reminder` | `event.manage` |
| `GET /admin/events/{id}/registrations.csv` | `registration.export` |
| `GET/POST/PATCH /admin/cfp` | `cfp.manage` |
| `GET/POST /admin/announcements`, `POST /admin/announcements/{id}/test`, `POST /admin/announcements/{id}/send` | `announcement.send` |
| `GET/POST/PATCH /admin/staff`, `POST /admin/staff/{id}/reset-2fa` | `staff.manage` |
| `GET /admin/audit` | `audit.view` |
| `GET /admin/email-stats` (subscribed / unsubscribed / suppressed counts) | `audit.view` |

CSV exports:

- **Every cell is escaped against spreadsheet formula injection**: a leading `=`, `+`, `-` or `@` gets a `'` prefix.
- Every export is recorded in the audit log.
- The registration export has no opt-in column. Opted-in addresses are only used by the announcement sender, so exports can't be used as a mailing list.

## Emails

Templates live in `backend/src/email/templates/` as Jinja2 text and simple HTML pairs, with autoescaping on.

| Template | May include |
|---|---|
| `verify_registration`, `verify_proposal` | event or CFP title (admin text), verify link. **No name or other user input.** |
| `already_registered` | event title, date, cancel link |
| `registration_confirmed` | cleaned name, event title, date/time in IST, location text, `.ics` file, cancel link |
| `event_reminder` | cleaned name, title, time, `join_url`, cancel link |
| `proposal_received` | cleaned name, **proposal title**, withdraw link |
| `proposal_accepted`, `proposal_rejected` | cleaned name, proposal title, fixed text, reply-to `info@` |
| `announcement` | admin subject and body, unsubscribe footer |
| `staff_invite`, `password_reset` | link only |

Rules:

- **Fixed sender:** `CppIndia <noreply@cppindia.co.in>`, reply-to `info@cppindia.co.in`. The From and Reply-To can't be set from any input.
- **Links come from settings**, never from the request: `SITE_BASE_URL` and `API_BASE_URL`, plus the token.
- **The proposal title only appears in emails sent after the address is verified**, i.e. only to its own author.
- **Cleaned name:** control characters removed, whitespace collapsed, anything that looks like a URL or email address replaced with nothing, max 80 characters. If the result is empty, use "there" ("Hi there").
- **Sender implementations:** `SmtpEmailSender` (used on dev, pointed at Mailpit) and, later, one for the chosen provider. Which one is used comes from the `EMAIL_BACKEND` setting. Tests use an in-memory sender that records messages.
- **Domain setup** (SPF, DKIM, DMARC) happens when going live, before the first real send.

## Frontend changes

Plain JavaScript and SCSS/Tailwind, matching the existing site.

| Area | Change |
|---|---|
| `vite.config.js` | dev `server.proxy` for `/api` → `http://localhost:8000` (or `http://api:8000` inside Docker), from an env var |
| `src/services/api/client.js` | `fetch` wrapper: base URL `VITE_API_BASE_URL` (default `/api/v1`), `credentials: 'include'`, `X-CSRF-Token` on non-GET, parses the error format, emits "session expired" on 401 |
| `src/stores/auth.js` (Pinia) | staff user, role, permissions, CSRF token (memory only) |
| `src/router/index.js` | new routes; `meta.permission` guard for `/dashboard/**` (UX only, the API enforces); dashboard routes lazy-loaded in their own chunk |
| `views/Events/RegisterView.vue` | `/events/:id/register` |
| `views/CallForSpeakers/CallForSpeakersView.vue` | form posts to the API; mailto kept only as the fallback text when the API is down |
| `views/Tokens/` | `VerifyView`, `CancelView`, `WithdrawView`, `UnsubscribeView`: each reads `?t=`, shows one button, shows the result |
| `views/Dashboard/` | Login, TOTP, AcceptInvite, ResetPassword, Proposals list + detail, Events + registrations, CFP calls, Announcements, Staff, Audit log |
| Events page / upcoming-talk card | the "Register" button goes to `/events/:id/register` when the API says registration is open; otherwise as today |
| `scripts/spa-routes.js` | add the new top-level routes so they get their own `index.html` and return 200 |
| Forms | hidden honeypot field; the submit button is disabled while sending; the same length limits as the API; accessible labels and error messages |

When the API is unreachable, the public pages still load. The forms show "Online registration is temporarily unavailable. Email info@cppindia.co.in", and the dashboard shows a clear error.

## Security and anti-phishing

1. **Permissions are checked on the server** for every admin route, with a test that fails if a route under `/admin` has no permission check.
2. **Cookies:** an httpOnly session cookie and a CSRF header for every state change. On dev there is no CORS at all (the Vite proxy makes it one origin). If production uses a separate API subdomain, CORS allows only `SITE_BASE_URL` with credentials.
3. **Tokens:**
   - Email-link tokens are 32 random bytes, stored only as a hash, single-use and with an expiry.
   - Unsubscribe tokens are HMAC-signed with their own secret.
   - Token checks compare in constant time.
4. **Opening a token link never changes anything.** Every action needs a `POST` from a button.
5. **Rate limits** (in-memory, one process; values in `config/default.json`):
   - Form submit: 5 per 10 minutes per IP.
   - Verification emails: 3 per hour per email address.
   - Token endpoints: 20 per 10 minutes per IP.
   - Login: 10 per 15 minutes per IP, plus the account lockout.
6. **Spam:** a honeypot field and a minimum time on the page (3 seconds) on both forms. If spam gets through anyway, Cloudflare Turnstile can be turned on with a config switch.
7. **No user content in unverified mail;** no user links in any mail; admin links only from the allowlist (`cppindia.co.in`, `discord.gg`, `discord.com`, `youtube.com`, `youtu.be`, `zoom.us`, `meet.google.com`, `github.com`, `linkedin.com`), configurable.
8. **The forms don't reveal anything:** form responses are the same whether or not the email has registered before; password reset responses are the same whether or not the account exists.
9. **Staff text shown in the dashboard** is rendered as text (`{{ }}`), never `v-html`.
10. **Security headers on the API:** `Content-Security-Policy: default-src 'none'`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`. Request size limit: 64 KB.
11. **Secrets** come only from env vars: `DATABASE_URL`, `SESSION_SECRET`, `UNSUBSCRIBE_SECRET`, `TOTP_ENCRYPTION_KEY`, and later `EMAIL_PROVIDER_API_KEY` and `EMAIL_WEBHOOK_SECRET`. `docker/.env` is **committed to git today**, so backend secrets must not go in it. Instead, add `backend/.env.example` (committed, placeholder values) and a local `backend/.env` (gitignored) that the API container loads.
12. **Audit:** every login (successful or failed), role change, decision, notify, reminder, announcement, export and `forget` is logged.

## Edge cases

| Case | Behaviour |
|---|---|
| Double-click on submit | button disabled while sending; the unique index stops a second registration |
| Last seat taken by two people at once | the row lock on confirm; the second gets "Event is full" |
| Registers, cancels, registers again | allowed (the unique index ignores cancelled rows) |
| Verify link clicked twice | second click shows "Already confirmed" |
| Verify link expired | "This link has expired. Please submit the form again." |
| Event closed between submit and verify | confirm refused with "Registration has closed" |
| Event `id` exists in DB but not in `events.json` (or the reverse) | the form page uses the API title; the admin events list flags DB events whose date is past |
| Event date changed by admin after people registered | the admin sees "Email registrants about the change?", which sends a fixed "event updated" template |
| Event cancelled | the admin disables registration and sends the fixed "event cancelled" template |
| CFP deadline | checked with server time on submit **and** on verify |
| More proposals than `max_per_email` | refused with a clear message (pending ones count) |
| Decision email bounces | the address is suppressed; the admin sees `failed` in the proposal's email history |
| Email provider down | the database change stands; `email_log` shows `failed`; the admin can press "Resend" on that row |
| Typo in email | the verification never arrives; the row is deleted after 48h; the person submits again |
| Uppercase or extra spaces in email | normalised before every lookup |
| Unsubscribe token for an email with no preferences row | a row is created with `announcements_opt_in = false` |
| Last admin tries to demote or deactivate themselves | refused |
| Staff member deactivated mid-session | all sessions revoked; the next request returns 401 |
| API down | static pages fine; forms show the fallback message |

## Testing

- **Backend (pytest + httpx, real Postgres):** each test runs in a SAVEPOINT that's rolled back. Required tests:
  - **Permission matrix:** every admin route × no session, moderator, admin gives the expected 401/403/200.
  - **Route coverage:** every route under `/admin` has a permission dependency.
  - **Forms:** valid submit, validation errors, honeypot, rate limit, duplicate email, closed/full event, CFP limit.
  - **Tokens:** single use, expiry, wrong purpose, opening the link changes nothing.
  - **Capacity:** two concurrent confirms for the last seat (two separate sessions).
  - **Email safety:** the verification templates are rendered with a malicious name and title, and the output must not contain them; every template that requires a footer has one.
  - **Unsubscribe:** page flow, one-click, opting out twice, suppressed address is never sent to, announcement recipients exclude opted-out and suppressed addresses.
  - **CSV:** formula-injection escaping.
  - **Alembic:** `upgrade head` and `downgrade base` against an empty database in CI.
- **Frontend (`node --test`, as today):** API client (error format, CSRF header, 401 handling), permission guard logic.
- **Manual check on dev:** every flow end to end with Mailpit (links work, unsubscribe headers present, `.ics` attached and opens), plus the forms on a phone over the local network. Real-mailbox checks wait until going live.

## Development environment

Everything runs on the developer's machine. No hosting, domain or email provider is needed.

**`docker/docker-compose.yml` gains these services** next to the existing `app` service:

| Service | Image | Port on host | Purpose |
|---|---|---|---|
| `postgres` | `postgres:16` | 5432 | database, data in a named volume |
| `api` | built from `backend/Dockerfile` | 8000 | FastAPI with `uvicorn --reload`, source mounted from `backend/` |
| `mailpit` | `axllent/mailpit` | 8025 (web), 1025 (SMTP) | catches every email; open http://localhost:8025 to read them |
| `pgadmin` (optional) | `dpage/pgadmin4` | 5050 | browse the database |

**Day-to-day:**

```bash
docker compose -f docker/docker-compose.yml up -d postgres api mailpit
docker compose -f docker/docker-compose.yml exec api alembic upgrade head
docker compose -f docker/docker-compose.yml exec api python -m src.cli create-admin --email you@example.com
docker compose -f docker/docker-compose.yml exec api python -m src.cli seed-dev   # sample event + CFP call
cd frontend && npm run dev                                                         # http://localhost:5173
```

- `alembic upgrade head` also runs automatically when the `api` container starts.
- `seed-dev` creates one open event (matching the upcoming talk's `id` in `events.json`), the always-open `tech-talks` CFP call and one moderator account, so every flow can be tried at once. It refuses to run unless `ENVIRONMENT=dev`.
- Two-factor login is still required on dev; use any authenticator app (Google Authenticator, 1Password, etc.).
- Dev settings: `ENVIRONMENT=dev`, `COOKIE_SECURE=false`, `EMAIL_BACKEND=smtp`, `SMTP_HOST=mailpit`, `SITE_BASE_URL=http://localhost:5173`, `API_BASE_URL=http://localhost:5173` (links go through the Vite proxy).
- Rate limits stay on in dev so they can be tested; the test suite uses a lower-limit `config/test.json`.

**Other:**

- **Logs:** structured JSON to stdout. No tokens, passwords or full request bodies are logged.
- **CI:** GitHub Actions runs pytest against a Postgres service and checks the Alembic upgrade/downgrade. It doesn't deploy anything.
- **The GitHub Pages deploy is unchanged.** Because the live site has no API yet, the new form pages must fall back gracefully there (the "temporarily unavailable" message). Until the backend is hosted, merging to `main` should keep the **old** Call for Speakers and Register behaviour on the live site, controlled by a build flag `VITE_FORMS_BACKEND=false`.

## Before going live (later, once dev testing is done)

Not part of this build. Listed so nothing is forgotten:

1. Choose hosting for the API and Postgres, and the production domain layout (same-domain `/api` proxy, or an API subdomain with CORS).
2. Choose the email provider; add its `EmailSender` implementation and the bounce/complaint webhook.
3. DNS: SPF, DKIM and DMARC for the sending domain.
4. Production compose or platform config with HTTPS, `COOKIE_SECURE=true`, real secrets and Postgres not exposed to the internet.
5. Nightly `pg_dump` backups kept off the server, and one restore test.
6. Real-mailbox checks: Gmail and Outlook inbox placement, the one-click unsubscribe button, the `.ics` file, the full flow on a phone.
7. Turn on `VITE_FORMS_BACKEND=true` for the live build.

## Build order

Each step can be merged on its own.

1. **Foundation:** `backend/` skeleton, settings and config, database, Alembic, error format, logger, dev compose (Postgres, API, Mailpit), `seed-dev`, CI.
2. **Staff auth:** staff users, sessions, TOTP, CSRF, invite, reset, `create-admin` CLI, audit log; dashboard shell with login.
3. **Email core:** `EmailSender` (SMTP → Mailpit), templates, `email_log`, `email_preferences`, tokens, unsubscribe endpoints and page.
4. **CFP:** CFP calls, proposals, verify and withdraw, dashboard proposal pages, decisions and notify.
5. **Registration:** events settings, registrations, verify and cancel, capacity, `.ics`, reminder, CSV export, Events page button.
6. **Announcements**, data retention job, `forget` CLI.
7. **Dev test pass:** go through every flow and edge case on dev, using Mailpit to read the emails. Then decide on hosting (see "Before going live").

## Later (explicitly deferred)

Waitlist, public accounts and "my registrations", Discord login, Discord webhook or bot, automatic reminders, editing proposals, blind review and scoring, conference sessions and tracks, payments, QR check-in, certificates, moving more content to the database, Contact form, Playwright end-to-end suite, Sentry.
