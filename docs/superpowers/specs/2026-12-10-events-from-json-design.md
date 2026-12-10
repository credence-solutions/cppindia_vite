# Dashboard Events from events.json — Design

**Date:** 2026-12-10 · **Size:** small · **Branch:** `feature/dynamic_changes`

## Intent

Events must be created only in `frontend/src/data/events.json` (the website's source). The dashboard
must list those events, not database rows, so it can never show an event the website doesn't have.

## Decision (approach A, chosen by the user)

- **`events.json` is the list.** The dashboard Events page and the Overview read it (bundled with
  the frontend) and show every event with its speaker, topic and date.
- **The database keeps registration settings only** (`events` table, keyed by the same `id`):
  registration on/off, open/close times, capacity, join link, location. A row is created the first
  time an admin saves settings for an event.
- **Title, start and end time come from `events.json`** (`title`, `date`, `time` "HH:MM IST",
  `endTime` "HH:MM"; no `endTime` means one hour). They are not editable in the dashboard; on save
  they are sent from `events.json`, so the API and emails keep working unchanged.
- If the saved title or time no longer matches `events.json`, the event page says so; saving
  re-syncs it (and offers to email registrants if the time moved, as today).
- An event in `events.json` with no `time` cannot have online registration (message shown).
- The **"New event" button is removed**. Database rows whose id is not in `events.json` are listed
  in a separate warning panel ("Not on the website") so their registrations stay reachable.
- The made-up February demo event is deleted from the dev database.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **A. events.json lists events; DB holds registration settings (chosen)** | No backend change; quick settings edits without a redeploy. |
| B. Everything, including settings, in events.json | Every capacity/join-link change needs a file edit and redeploy; backend reads a frontend file. |

## Non-goals

No backend/API change; no change to the public site or registration flow.
