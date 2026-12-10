# Staff Dashboard Redesign and Demo Data — Design

**Date:** 2026-12-10
**Size:** Medium (12 dashboard pages + shared layout; one dev data script)
**Branch:** `feature/dynamic_changes` (never merged to `main`)

## Intent

The staff dashboard at `/dashboard` works but looks messy: plain text navigation, no page headers,
no overview, and every page styles its own tables, buttons and filters (e.g. the Audit log filter box
floats in the middle of the page). The user wants it to look professional and attractive. The local
dev database is also full of test leftovers (`t19`, `t21`, `T20 Optin`, 300-recipient logs), which
makes the dashboard hard to read; it should hold 3–4 readable entries per table with proper names.

## Goals

1. A consistent, professional look across every dashboard page, in light and dark theme.
2. A proper app shell: sidebar with logo, icons, active state and the signed-in user.
3. Every page has a header (title, one-line description, primary action).
4. The home page becomes an **Overview**: count cards, recent proposals, upcoming events, sessions.
5. Shared building blocks for tables, status badges, buttons, form fields, cards and dialogs.
6. Login, invite and reset pages: a centred card with the CppIndia logo.
7. Dev database reset to small, readable demo data.

## Non-goals

- No change to what any page does, its API calls, permissions or validation.
- No new features beyond the Overview summary (which only reads existing endpoints).
- No change to the public site.

## Anti-goals

- Breaking the light/dark theme picker (all colours must come from the existing CSS variables).
- Using `v-html` for any staff or user text.
- Losing keyboard access or labels on forms and dialogs.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A. Shared dashboard UI kit + restyle each page (chosen)** | A handful of small components (`PageHeader`, `StatCard`, `DataTable` styles, `StatusBadge`, `UiCard`) and a few utility classes; each page swaps its ad-hoc markup for them. Consistent and keeps the site's brand. |
| B. Add a component library (e.g. PrimeVue, Vuetify) | Fast polished widgets, but a large new dependency, a second design language next to the site's, and theming work to match the brand. |
| C. Restyle each page in place with Tailwind only | No new files, but repeats the current problem: each page drifts again. |

## Decisions

- **Brand:** keep the site's colour variables (`primary`, `secondary`, `ink`, `surface`, `canvas`,
  `wire`) and font; the existing theme picker keeps working.
- **Icons:** inline SVG (small set in one component), no icon dependency.
- **Overview cards (admin):** proposals total, proposals awaiting a decision, upcoming events,
  confirmed registrations. Moderators see only the cards their permissions allow.
- **Demo data:** a one-off dev script (not committed as a command) that empties every table and
  inserts:
  - staff: keep `admin@admin.com` / `Admin@123`; add Priya Sharma (admin), Rahul Verma and
    Ananya Iyer (moderators), passwords readable, 2FA off (current setting);
  - events: `talk-2027-01-14-mahendra-garodi` (open, capacity 100, 4 registrations),
    `cppindiacon-2024` (past), one February 2027 talk;
  - CFP calls: Tech Talks (rolling), CppIndiaCon 2027 (closes Mar 2027), Lightning Talks (disabled);
  - 4 proposals with realistic titles across statuses, 3 notes, 3 announcements (1 sent, 2 drafts),
    3 email preferences;
  - email log, audit log, sessions and tokens emptied.

## Left to the builder

Exact spacing, icon shapes, badge colours per status, and responsive breakpoints, within the
existing Tailwind setup.
