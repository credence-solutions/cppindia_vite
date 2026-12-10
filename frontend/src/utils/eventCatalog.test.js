import { test } from 'node:test'
import assert from 'node:assert/strict'
import { jsonEventSchedule, mergeEventLists, scheduleDiffers, eventDateIso } from './eventCatalog.js'

const TALK = { id: 'talk-a', title: 'Talk A', date: '2027-01-14', time: '19:00 IST', endTime: '20:00', status: 'upcoming' }
const CON = { id: 'con', title: 'Con', date: '2024-08-24', time: '09:00 IST', endTime: '18:00', status: 'past' }
const CONTEST = { id: 'contest', title: 'Contest', date: '2021-06-11', status: 'past' }

test('schedule converts events.json IST times to UTC', () => {
  assert.deepEqual(jsonEventSchedule(TALK), {
    title: 'Talk A', starts_at: '2027-01-14T13:30:00.000Z', ends_at: '2027-01-14T14:30:00.000Z',
  })
})

test('missing endTime means one hour', () => {
  assert.equal(jsonEventSchedule({ ...TALK, endTime: undefined }).ends_at, '2027-01-14T14:30:00.000Z')
})

test('no time means no schedule', () => {
  assert.equal(jsonEventSchedule(CONTEST), null)
})

test('merge keeps events.json order, attaches settings, flags past and orphans', () => {
  const db = [
    { id: 'talk-a', counts: { confirmed: 3 } },
    { id: 'ghost', title: 'Ghost', counts: { confirmed: 1 } },
  ]
  const now = Date.parse('2026-12-10T12:00:00Z')
  const { events, orphans } = mergeEventLists([TALK, CON, CONTEST], db, now)
  assert.deepEqual(events.map((e) => e.id), ['talk-a', 'con', 'contest'])
  assert.equal(events[0].settings.counts.confirmed, 3)
  assert.equal(events[1].settings, null)
  assert.deepEqual(events.map((e) => e.isPast), [false, true, true])
  assert.deepEqual(orphans.map((o) => o.id), ['ghost'])
})

test('an event is past once its end time has passed, not at midnight', () => {
  const during = Date.parse('2027-01-14T14:00:00Z')
  const after = Date.parse('2027-01-14T14:31:00Z')
  assert.equal(mergeEventLists([TALK], [], during).events[0].isPast, false)
  assert.equal(mergeEventLists([TALK], [], after).events[0].isPast, true)
})

test('scheduleDiffers spots a renamed or moved event', () => {
  const sched = jsonEventSchedule(TALK)
  const saved = { title: 'Talk A', starts_at: '2027-01-14T13:30:00+00:00', ends_at: '2027-01-14T14:30:00+00:00' }
  assert.equal(scheduleDiffers(saved, sched), false)
  assert.equal(scheduleDiffers({ ...saved, title: 'Old title' }, sched), true)
  assert.equal(scheduleDiffers({ ...saved, starts_at: '2027-01-14T12:30:00+00:00' }, sched), true)
  assert.equal(scheduleDiffers(saved, null), false)
})

test('eventDateIso: start time, or midday IST on the date when there is no time', () => {
  assert.equal(eventDateIso(TALK), '2027-01-14T13:30:00.000Z')
  assert.equal(eventDateIso(CONTEST), '2021-06-11T06:30:00.000Z')
})
