import { test } from 'node:test'
import assert from 'node:assert/strict'
import { statusTone } from './statusTone.js'

test('good outcomes are success', () => {
  for (const s of ['accepted', 'confirmed', 'sent', 'enabled', 'active']) assert.equal(statusTone(s), 'success', s)
})

test('negative outcomes are danger', () => {
  for (const s of ['rejected', 'cancelled', 'withdrawn', 'failed', 'deactivated']) {
    assert.equal(statusTone(s), 'danger', s)
  }
})

test('in-between states are warning', () => {
  for (const s of ['maybe', 'pending_verification', 'sending', 'queued']) assert.equal(statusTone(s), 'warning', s)
})

test('new work is info', () => {
  for (const s of ['submitted', 'draft']) assert.equal(statusTone(s), 'info', s)
})

test('case-insensitive, unknown is neutral', () => {
  assert.equal(statusTone('Accepted'), 'success')
  assert.equal(statusTone('something-else'), 'neutral')
  // switched off on purpose, not an error
  assert.equal(statusTone('disabled'), 'neutral')
  assert.equal(statusTone(undefined), 'neutral')
})
