# Dev test checklist: registration and CFP backend

Walked on 2026-12-09 on the running dev stack (existing dev DB, no volumes deleted). Test records
use the `t21-` prefix (events `t21-*`, CFP calls `t21-cfp*`, emails `t21-*@example.com`).

Method key: **API** = curl/Python through the Vite proxy (`http://localhost:5173/api`), emails read from
Mailpit's API; **UI** = Playwright-driven browser; **DB** = checked with psql; **unit** = covered by
the automated suite only (not re-walked); **manual** = needs a human or a real device/mailbox.

Legend: `[x]` passed, `[ ]` not run or failed (reason given).

## Known pre-existing issue

- `npm run lint` fails on `main` already (missing `frontend/.gitignore` for `--ignore-path`;
  `@rushstack/eslint-patch` cannot be loaded). Not a gate for this branch.

## Flow 1: Event registration

- [x] Registration status endpoint returns `open`, `not_started`, `closed`, `full` and 404 correctly (API)
- [x] Form page shows the API title and IST time; submit shows "Check your inbox to confirm your registration" (UI)
- [x] Verification email has no user-typed content (only the admin-set event title and a link) (API)
- [x] Opening the verify link / GET does nothing; the Confirm button POSTs and confirms (UI + API)
- [x] Confirmation email has the `.ics` attachment (text/calendar, correct times) and a cancel link (API)
- [x] Marketing opt-in saved to `email_preferences` only after confirm (API + DB)
- [x] Same email already confirmed: same "check your email" response, plus an "already registered" email (API)
- [x] Same email pending: another verification email, limited per address (API)
- [x] Capacity: two concurrent confirms for the last seat, one confirmed and one gets `full`, losing row deleted (API)
- [x] Cancel link: page action POSTs, status becomes cancelled; second click says already cancelled (API)
- [x] Reminder: stale recipient count refused (409), correct count sends to confirmed only, audited (API)
- [x] Event updated / cancelled notices send the fixed templates to confirmed registrants (API)
- [x] CSV export: formula-like names escaped (`=cmd|calc` becomes `'=cmd|calc`), moderator gets 403 (API)

## Flow 2: Call for Speakers

- [x] `GET /public/cfp` lists open calls only (closed call disappears) (API)
- [x] Submit, verification email, confirm, "We received your proposal" email with withdraw link (API)
- [x] Non-ASCII name (`Zoë O'Neil`) survives into the email greeting (API)
- [x] Unknown topic rejected; topics list matches the frontend (API + UI)
- [x] `max_per_email` enforced (second proposal refused with `PROPOSAL_LIMIT`) (API)
- [x] Moderator sees proposals, can add notes, does not see the speaker email; cannot decide or notify (403) (API)
- [x] Admin sets accepted / rejected / maybe: no email is sent by that action (API)
- [x] "Send decision emails": sends accepted/rejected templates, skips `maybe`, sets `decision_notified_at`, repeat run skips already notified (API)
- [x] Decision after notification refused (`DECISION_ALREADY_SENT`) (API)
- [x] Withdraw: works before a decision email, repeat says already withdrawn, refused after a decision email (API)
- [x] CFP page falls back to "Online submission isn't available right now. Email info@cppindia.co.in" with the API down (UI)

## Flow 3: Staff login

- [x] `create-admin` CLI sends invite email and prints the link; invite start, accept with TOTP (API)
- [x] Admin invites a moderator from the API; invite link is single-use (second accept gives 400) (API)
- [x] Login is password then TOTP; session cookie is httpOnly, SameSite=lax, Path=/api, no Secure on dev (API)
- [x] State-changing request without the CSRF header is refused (403 `CSRF_FAILED`) (API)
- [x] 5 failed passwords lock the account for 15 minutes; correct password while locked gets `ACCOUNT_LOCKED`; failures audited (API + DB)
- [x] Per-IP login rate limit returns 429 (API)
- [x] Password reset: same 202 response for known and unknown emails, unknown gets no mail, link single-use, all sessions revoked (API)
- [x] Lost 2FA: admin resets 2FA, old password and sessions are cleared, lock cleared, person re-enrols from a new invite with a new secret (API)
- [x] Moderator gets 403 on staff, audit, CSV, reminder; unauthenticated gets 401 (API)
- [x] Dashboard shows staff session in the browser, events list and event form in IST (UI)
- [x] Audit log records login, invite, deactivate, role/2FA changes, event and announcement actions (API + DB)

## Flow 4: Unsubscribe

- [x] Announcement email has footer unsubscribe link and `List-Unsubscribe-Post: List-Unsubscribe=One-Click` (API / Mailpit)
- [x] `List-Unsubscribe` header is the plain `<http://localhost:5173/api/v1/public/unsubscribe/one-click?t=...>` (raw message in Mailpit, re-checked 2026-12-10 after the fix in `e9506d4`); POSTing that URL returns 200 and sets opt-in false with `changed_via=one_click` (API + DB)
- [x] `GET /unsubscribe?t=` returns masked address (`t2***@example.com`); bad token gives 400 (API)
- [x] POST unsubscribe sets opt-in false with `changed_via=unsubscribe_link`; doing it twice is harmless (API + DB)
- [x] One-click POST (`application/x-www-form-urlencoded`, `List-Unsubscribe=One-Click`, token in query, via the proxy URL from the header) returns 200 with empty body; also 200 with no body and on repeat (API)
- [x] Unsubscribe token for an email with no preferences row creates a row with opt-in false (API + DB)
- [x] Opting back in happens only through a ticked form checkbox (registration without the box leaves it false; proposal with the box sets true, `changed_via=form`) (API + DB)
- [x] Admin can mark an address suppressed (`changed_via=admin`); later sends to it are logged `skipped_suppressed` and nothing reaches Mailpit; moderator gets 403 (API + DB)
- [ ] Provider webhook for bounces/complaints: not built yet (built when the provider is chosen)

## Flow 5: Announcements

- [x] Link outside the allowlist rejected on save (`DISALLOWED_LINKS`); subject over 120 / body over 5000 rejected (API)
- [x] Moderator gets 403 (API)
- [x] "Send test to myself" delivers with footer and headers even though the sender is not subscribed (API)
- [x] Send requires typing `SEND` (lowercase refused), shows recipient count, returns 202 (API)
- [x] Recipients are exactly the opted-in, not-suppressed addresses (3); not-opted-in, suppressed and unsubscribed got nothing (API)
- [x] Status becomes `sent`, second send refused (`NOT_DRAFT`), audit entry with recipient count (API + DB)
- [x] Restart mid-send resumes unsent rows: 302 recipients, API container killed (`docker kill`) after 100 were sent and 202 were still `queued`; on restart the announcement finished as `sent`, `email_log` shows 302 `sent`, Mailpit has 302 messages to 302 distinct addresses, nobody got two (API + DB + Mailpit, 2026-12-10)

## Edge cases

- [x] Double-click on submit: button disabled while sending; unique index stops a second registration (UI: single submit; API: duplicate returns the same response with one row)
- [x] Last seat taken by two people at once: second gets "full" (API, threaded)
- [x] Register, cancel, register again: allowed (API)
- [x] Verify link clicked twice: `already_confirmed` (API)
- [x] Verify link expired: 410 "This link has expired. Please submit the form again." (API, token backdated in DB)
- [x] Event closed between submit and verify: result `closed`, pending row removed; works again after reopening only via a new submit (API)
- [x] Event id in DB but not in `events.json`: the form page uses the API title (`t21 Event <b>x</b>`, rendered as text); admin events list flags past DB events (`is_past: true`) (UI + API)
- [x] Event date changed after people registered: upsert returns `time_changed: true`; "event updated" notice sent to confirmed registrants (API)
- [x] Event cancelled: registration disabled and "cancelled" template sent (API)
- [x] CFP deadline checked on submit (`CFP_CLOSED`) and on verify (`closed`) (API)
- [x] More proposals than `max_per_email` refused (API)
- [ ] Decision email bounces, address suppressed, admin sees `failed`: webhook not built; suppression by hand skips sends (see Flow 4); resend path covered by the next item
- [x] Email provider down: database change stands, `email_log` shows `failed` with the error, admin "Resend" sends it and logs `sent` (API; a second API container with an unreachable SMTP host)
- [x] Typo in email: pending rows older than 48h are deleted by the retention job (API restart, row backdated 72h; audit `retention.run`)
- [x] Uppercase or extra spaces in email normalised before lookup (API; `  T21-FLOW1@EXAMPLE.COM ` matched the existing registration)
- [x] Unsubscribe token for email with no preferences row: row created with opt-in false (see Flow 4)
- [x] Last admin tries to demote or deactivate themselves: refused (`CANNOT_MODIFY_SELF`; also cannot reset own 2FA). The separate `LAST_ADMIN` rule was not walked because the dev DB has several admins; unit tests cover it
- [x] Staff member deactivated mid-session: next request returns 401, login refused (API)
- [x] API down: static pages fine; register and CFP forms show the fallback message (UI, API container stopped then restarted)

## Review focus items

- [x] 1. One-click unsubscribe accepts form-encoded `POST` with token in the query and returns 200 (API; the Gmail button itself is manual after going live)
- [x] 2. Autofill plus quick click (under 3 seconds): the page shows "Please take a moment and submit again." and not "Check your inbox" (UI)
- [x] 3. Names in Devanagari, Tamil, accented Latin survive `clean_name` (unit test; `Zoë O'Neil` verified end to end)
- [x] 4. IST entry from a non-IST browser: `19:00` for 14 Jan 2027 stores `2027-01-14T13:30:00Z` and shows `19:00` (unit tests in `ist.test.js`, including the `TZ=America/New_York` run; UI shows `7:00 PM IST` and an input value of `2027-01-14T19:00`. The walk browser was in IST, so the non-IST case rests on the unit test)
- [x] 5. 2000 emoji accepted, 2001 rejected by both frontend validator (UI, counter shows 2000 / 2000) and API (202 / 422) (UI + API)

## Other

- [x] Forms on a phone-sized screen over the local network (`vite --host`, opened at the machine's LAN IP, 390×844 viewport): registration and Call for Speakers layouts fit with no sideways scroll; both forms submit, and the proposal verify link confirms (UI + DB, 2026-12-10). Checked in a desktop browser at phone size, not on a physical phone
- [ ] Gmail's own unsubscribe button and real mailbox delivery: only after going live

## Issues found

1. ~~**`List-Unsubscribe` header encoded as RFC 2047 encoded-word**~~ Fixed in `e9506d4`, re-checked 2026-12-10. See Flow 4.
2. Minor, no action required: the raw API validation message for an unticked Code of Conduct box is "Input should be True" (the UI shows its own message "You must accept the Code of Conduct.").
3. Note on test method: `seed-dev` was run once during the walk to check idempotency; it re-wrote the seeded event (`talk-2027-01-14-mahendra-garodi`) and `tech-talks` call to their seed values.

No other failures.

## Verification run (2026-12-09)

- `$DC exec api pytest -q`: 287 passed
- `$DC exec api pytest tests/test_database.py -v`: 3 passed (includes Alembic head/base)
- `cd frontend && npm test`: 57 passed, plus 4 passed in the `TZ=America/New_York` run
- `cd frontend && npm run build` and `VITE_BASE_PATH=/cppindia_vite/ npm run build`: both succeed

## Verification run (2026-12-10)

- `$DC exec api pytest -q`: 317 passed
- `cd frontend && npm test`: 65 passed, plus 4 passed in the `TZ=America/New_York` run
