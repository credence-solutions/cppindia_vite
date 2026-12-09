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
