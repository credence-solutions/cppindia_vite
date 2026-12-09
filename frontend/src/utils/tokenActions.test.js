import { test } from 'node:test'
import assert from 'node:assert/strict'
import { verifyOutcome, tokenErrorCopy } from './tokenActions.js'

test('confirmed / already confirmed verify results are successes', () => {
  assert.deepEqual(verifyOutcome({ kind: 'registration', result: 'confirmed' }),
    { text: "You're confirmed. Check your inbox for the details.", isError: false })
  assert.equal(verifyOutcome({ kind: 'proposal', result: 'already_confirmed' }).isError, false)
})

test('full and closed verify results render as failures', () => {
  assert.deepEqual(verifyOutcome({ kind: 'registration', result: 'full' }),
    { text: 'Sorry, this event is full.', isError: true })
  assert.deepEqual(verifyOutcome({ kind: 'registration', result: 'closed' }),
    { text: 'Registration has closed.', isError: true })
  assert.deepEqual(verifyOutcome({ kind: 'proposal', result: 'closed' }),
    { text: 'This call for speakers has closed.', isError: true })
})

test('unknown verify result falls back to Done.', () => {
  assert.deepEqual(verifyOutcome({ kind: 'x', result: 'y' }), { text: 'Done.', isError: false })
})

test('expired-link copy only suggests resubmitting for verify links', () => {
  assert.equal(tokenErrorCopy('verify', 'TOKEN_EXPIRED'), 'This link has expired. Please submit the form again.')
  for (const action of ['cancel', 'withdraw', 'unsubscribe']) {
    assert.equal(tokenErrorCopy(action, 'TOKEN_EXPIRED'), 'This link has expired.', action)
  }
  assert.equal(tokenErrorCopy('cancel', 'TOKEN_INVALID'), "This link isn't valid.")
  assert.equal(tokenErrorCopy('cancel', 'NETWORK_ERROR'), 'Could not reach the server. Please try again.')
  assert.equal(tokenErrorCopy('cancel', 'OTHER'), null)
})
