# Staff Dashboard Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give `/dashboard` a consistent, professional look and reset the dev database to small, readable demo data.

**Architecture:** A small dashboard UI kit (`src/components/dashboard/ui/`) plus shared class strings and one SCSS partial; every dashboard page swaps its ad-hoc markup for the kit. No API, permission or behaviour changes. Demo data comes from a one-off script run inside the API container.

**Tech Stack:** Vue 3 (`<script setup>`), Tailwind with the site's CSS-variable colours, SCSS, `node --test`; FastAPI/SQLAlchemy models for the data script.

**Spec:** `docs/superpowers/specs/2026-12-10-dashboard-redesign-design.md`

## Global Constraints

- Colours only from existing tokens (`primary`, `secondary`, `ink`, `ink-2`, `ink-3`, `surface`, `canvas`, `wire`, `wire-light`); light and dark theme must both read well.
- No `v-html` for staff or user text; no new npm dependencies; icons are inline SVG.
- Page behaviour, API calls, validation messages and permission checks stay exactly as they are.
- Every form control keeps a visible label; dialogs keep `role="dialog"`, `aria-modal`, Esc to cancel.
- Branch `feature/dynamic_changes` only; never merge to `main`.

## Review Focus

- Moderator view: Overview and nav must only show what their permissions allow (no admin-only cards or 403 errors on load).
- Long text (titles, user agents, audit JSON, emails) must wrap or truncate, never push the page sideways at 1280px or 390px.
- Dark theme: badges, table stripes and inputs stay legible.
- Empty states: a page with no rows shows a friendly empty message, not a blank table.
- Existing frontend tests (`maxlength.test.js`, `staffConfirm.test.js`) still pass: `maxlength` attributes and confirm flows unchanged.

---

### Task 1: Demo data reset

**Files:** Create (not committed): `$SCRATCHPAD/seed_demo.py`

- [ ] Empty every table (`TRUNCATE ... CASCADE` on all app tables except `alembic_version`), keeping no rows.
- [ ] Insert per the spec: 4 staff (`admin@admin.com`/`Admin@123` admin, Priya Sharma admin, Rahul Verma and Ananya Iyer moderators; 2FA off), 3 events, 4 registrations on the January talk, 3 CFP calls, 4 proposals, 3 notes, 3 announcements, 3 email preferences.
- [ ] Run in the API container; verify each table has ≤ 4 rows and readable names.

### Task 2: UI kit

**Files:**
- Create: `src/components/dashboard/ui/DashIcon.vue` (`name` prop: overview, proposals, cfp, events, announcements, staff, audit, logout, plus, back, mail, users, calendar, inbox, check)
- Create: `src/components/dashboard/ui/PageHeader.vue` (props `title`, `subtitle`, optional `back` route; `actions` slot)
- Create: `src/components/dashboard/ui/StatCard.vue` (props `label`, `value`, `icon`, `hint`, optional `to`)
- Create: `src/components/dashboard/ui/StatusBadge.vue` (prop `status`; uses `statusTone`)
- Create: `src/components/dashboard/ui/UiPanel.vue` (optional `title`, `subtitle`; `actions` slot; padded or flush)
- Create: `src/utils/statusTone.js` — `statusTone(status: string) => 'success'|'danger'|'warning'|'info'|'neutral'`
- Create: `src/utils/statusTone.test.js`
- Modify: `src/views/Dashboard/authUi.js` — add `labelClass`, `tableClass`, refine `inputClass`, `cardClass`
- Create: `src/styles/dashboard.scss` (table, badge tones) imported by `DashboardLayout.vue`

- [ ] Test: `statusTone('accepted'|'confirmed'|'sent'|'Enabled') === 'success'`, `'rejected'|'cancelled'|'withdrawn'|'failed' === 'danger'`, `'maybe'|'pending_verification'|'sending'|'queued' === 'warning'`, `'submitted'|'draft' === 'info'`, unknown → `'neutral'`. Run `node --test src/utils/statusTone.test.js` → fails, implement, passes.

### Task 3: Shell and Overview

**Files:** Modify `DashboardLayout.vue`, `DashboardHomeView.vue`

- [ ] Sidebar: logo + "Staff dashboard", nav with icons and active state, user card (initials avatar, name, role badge), Log out; mobile: top bar with horizontal scrolling nav.
- [ ] Overview: greeting + date; StatCards (Proposals, Awaiting decision = status `submitted`, Upcoming events = not `is_past`, Confirmed registrations across upcoming events) from `listProposals({})` and `listEvents()` — each only when `auth.can('proposal.view')` / `auth.can('registration.view')`; Recent proposals panel (latest 4); Upcoming events panel; Sessions panel (existing behaviour).

### Task 4: Restyle content pages

**Files:** Modify `ProposalsView.vue`, `ProposalDetailView.vue`, `CfpCallsView.vue`, `EventsView.vue`, `EventDetailView.vue`, `EventForm.vue`, `AnnouncementsView.vue`, `StaffView.vue`, `AuditView.vue`, `EmailHistory.vue`, `ConfirmDialog.vue`

- [ ] Each page: `PageHeader` with subtitle and its primary action; filters in a toolbar row; lists/tables inside `UiPanel`; statuses via `StatusBadge`; empty states; Audit filter aligned in the toolbar.

### Task 5: Auth pages

**Files:** Modify `LoginView.vue`, `AcceptInviteView.vue`, `ResetPasswordView.vue`

- [ ] Centred card with logo, title and subtitle; same fields and flows.

### Task 6: Verify and commit

- [ ] `npm test` (all pass incl. new statusTone test), `npm run build` succeeds.
- [ ] Screenshots as admin and moderator, light and dark, 1280px and 390px, of Overview, Proposals, Event detail, Audit.
- [ ] Commit spec, plan and frontend changes; push `feature/dynamic_changes`.
