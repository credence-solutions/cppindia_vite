import { test } from 'node:test'
import assert from 'node:assert/strict'
import { istInputToUtcIso, utcIsoToIstInput, formatIst, formatIstDate } from './ist.js'

test('IST input converts independent of TZ', () => {
  assert.equal(istInputToUtcIso('2027-01-14T19:00'), '2027-01-14T13:30:00.000Z')
  assert.equal(utcIsoToIstInput('2027-01-14T13:30:00Z'), '2027-01-14T19:00')
})

test('IST conversion rolls over the date', () => {
  assert.equal(istInputToUtcIso('2027-01-14T02:00'), '2027-01-13T20:30:00.000Z')
  assert.equal(utcIsoToIstInput('2027-01-13T20:30:00.000Z'), '2027-01-14T02:00')
})

test('formatIst renders a readable IST label', () => {
  assert.equal(formatIst('2027-01-14T13:30:00Z'), 'Thu, 14 Jan 2027, 7:00 PM IST')
  assert.equal(formatIst('2027-01-14T06:30:00Z'), 'Thu, 14 Jan 2027, 12:00 PM IST')
})

test('empty IST input converts to null (optional datetime fields)', () => {
  assert.equal(istInputToUtcIso(''), null)
  assert.equal(istInputToUtcIso(null), null)
  assert.equal(istInputToUtcIso(undefined), null)
})

test('formatIstDate renders the IST calendar date only', () => {
  assert.equal(formatIstDate('2027-01-14T13:30:00Z'), '14 Jan 2027')
  // 20:00 UTC is already the next day in IST
  assert.equal(formatIstDate('2027-01-14T20:00:00Z'), '15 Jan 2027')
})
