// Events are listed from events.json (the website's source); the database only holds each
// event's registration settings, keyed by the same id. These helpers join the two.
import { istInputToUtcIso } from './ist.js'

const HOUR_MS = 60 * 60 * 1000
const hhmm = (s) => /(\d{1,2}):(\d{2})/.exec(s || '')

// { title, starts_at, ends_at } in UTC from events.json's IST `date`, `time` ("19:00 IST")
// and `endTime` ("20:00"; missing = one hour). null when the event has no time.
export function jsonEventSchedule(e) {
  const start = hhmm(e.time)
  if (!e.date || !start) return null
  const at = (m) => istInputToUtcIso(`${e.date}T${m[1].padStart(2, '0')}:${m[2]}`)
  const starts_at = at(start)
  const end = hhmm(e.endTime)
  const ends_at = end ? at(end) : new Date(Date.parse(starts_at) + HOUR_MS).toISOString()
  return { title: e.title, starts_at, ends_at }
}

// When the event is over: its end time, or the end of its IST day when it has no time.
function endsAtMs(e) {
  const sched = jsonEventSchedule(e)
  if (sched) return Date.parse(sched.ends_at)
  return Date.parse(istInputToUtcIso(`${e.date || '1970-01-01'}T23:59`))
}

// events: every events.json entry (file order) with `settings` (the DB row or null) and `isPast`.
// orphans: DB rows whose id is not in events.json.
export function mergeEventLists(jsonEvents, dbEvents, nowMs = Date.now()) {
  const byId = new Map(dbEvents.map((d) => [d.id, d]))
  const events = jsonEvents.map((e) => ({ ...e, settings: byId.get(e.id) ?? null, isPast: endsAtMs(e) < nowMs }))
  const known = new Set(jsonEvents.map((e) => e.id))
  return { events, orphans: dbEvents.filter((d) => !known.has(d.id)) }
}

// True when the saved settings' title or times no longer match events.json.
export function scheduleDiffers(saved, sched) {
  if (!saved || !sched) return false
  const same = (a, b) => Date.parse(a) === Date.parse(b)
  return saved.title !== sched.title || !same(saved.starts_at, sched.starts_at) || !same(saved.ends_at, sched.ends_at)
}

// A moment on the event's day for date tiles and sorting: its start, or midday IST.
export function eventDateIso(e) {
  return jsonEventSchedule(e)?.starts_at ?? istInputToUtcIso(`${e.date}T12:00`)
}
