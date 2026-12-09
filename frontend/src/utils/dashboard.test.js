import { test } from 'node:test'
import assert from 'node:assert/strict'
import { summariseNotify } from './dashboard.js'

const P = [
  { id: 1, status: 'accepted' },
  { id: 2, status: 'rejected' },
  { id: 3, status: 'maybe' },
  { id: 4, status: 'submitted' },
  { id: 5, status: 'accepted' },
]

test('summariseNotify counts accepted and rejected, skips the rest', () => {
  assert.deepEqual(summariseNotify(P, [1, 2, 3, 4, 5]), { accepted: 2, rejected: 1, skipped: 2 })
})

test('summariseNotify only counts selected ids', () => {
  assert.deepEqual(summariseNotify(P, [5]), { accepted: 1, rejected: 0, skipped: 0 })
  assert.deepEqual(summariseNotify(P, []), { accepted: 0, rejected: 0, skipped: 0 })
})

test('summariseNotify accepts a Set and ignores unknown ids', () => {
  assert.deepEqual(summariseNotify(P, new Set([2, 99])), { accepted: 0, rejected: 1, skipped: 0 })
})

test('summariseNotify treats already-notified proposals as skipped', () => {
  const sent = [{ id: 1, status: 'accepted', decision_notified_at: '2026-12-09T06:00:00Z' }, { id: 2, status: 'rejected', decision_notified_at: null }]
  assert.deepEqual(summariseNotify(sent, [1, 2]), { accepted: 0, rejected: 1, skipped: 1 })
})

import { needsChangePrompt, recipientsText, isSendConfirmed, eventToForm, eventFormToPayload, blankEventForm } from './dashboard.js'

test('needsChangePrompt only when time changed and someone is confirmed', () => {
  assert.equal(needsChangePrompt({ time_changed: true, confirmed_count: 3 }), true)
  assert.equal(needsChangePrompt({ time_changed: true, confirmed_count: 0 }), false)
  assert.equal(needsChangePrompt({ time_changed: false, confirmed_count: 5 }), false)
  assert.equal(needsChangePrompt(null), false)
})

test('recipientsText pluralises and handles zero', () => {
  assert.equal(recipientsText(0), 'There are no confirmed registrants to email.')
  assert.equal(recipientsText(1), 'This will email 1 confirmed registrant.')
  assert.equal(recipientsText(12), 'This will email 12 confirmed registrants.')
  assert.equal(recipientsText(1, 'subscriber'), 'This will email 1 subscriber.')
  assert.equal(recipientsText(2, 'subscriber'), 'This will email 2 subscribers.')
})

test('isSendConfirmed needs exactly SEND', () => {
  assert.equal(isSendConfirmed('SEND'), true)
  assert.equal(isSendConfirmed(' SEND '), true)
  assert.equal(isSendConfirmed('send'), false)
  assert.equal(isSendConfirmed(''), false)
})

test('eventFormToPayload converts IST inputs and nulls blanks', () => {
  const f = { ...blankEventForm(), title: ' Talk ', starts_at: '2027-01-14T19:00', ends_at: '2027-01-14T20:30',
    registration_opens_at: '', registration_closes_at: '', capacity: '', join_url: '  ', location_text: ' Online ', registration_enabled: true }
  assert.deepEqual(eventFormToPayload(f), {
    title: 'Talk', starts_at: '2027-01-14T13:30:00.000Z', ends_at: '2027-01-14T15:00:00.000Z',
    registration_opens_at: null, registration_closes_at: null, registration_enabled: true,
    capacity: null, join_url: null, location_text: 'Online',
  })
  assert.equal(eventFormToPayload({ ...f, capacity: '50' }).capacity, 50)
})

test('eventToForm round-trips through eventFormToPayload', () => {
  const ev = { title: 'T', starts_at: '2027-01-14T13:30:00Z', ends_at: '2027-01-14T15:00:00Z',
    registration_opens_at: null, registration_closes_at: '2027-01-14T12:00:00Z', registration_enabled: false,
    capacity: 40, join_url: 'https://x.example/j', location_text: 'Online' }
  const form = eventToForm(ev)
  assert.equal(form.starts_at, '2027-01-14T19:00')
  assert.equal(form.registration_opens_at, '')
  const p = eventFormToPayload(form)
  assert.equal(p.registration_closes_at, '2027-01-14T12:00:00.000Z')
  assert.equal(p.capacity, 40)
  assert.equal(p.join_url, 'https://x.example/j')
})
