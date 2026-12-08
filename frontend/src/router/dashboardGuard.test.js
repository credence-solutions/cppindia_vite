import { test } from 'node:test'
import assert from 'node:assert/strict'
import { dashboardGuard } from './dashboardGuard.js'

const route = (meta, fullPath = '/dashboard/x') => ({ fullPath, matched: [{ meta }] })
const staff = (permissions = []) => ({ isStaff: true, can: (p) => permissions.includes(p) })
const anon = { isStaff: false, can: () => false }

test('guard sends anonymous user to login with next', () => {
  assert.deepEqual(dashboardGuard(route({ requiresStaff: true }, '/dashboard/proposals'), anon), {
    name: 'DashboardLogin',
    query: { next: '/dashboard/proposals' },
  })
})

test('guard lets public dashboard pages through', () => {
  assert.equal(dashboardGuard(route({ public: true }), anon), true)
})

test('guard sends moderator without permission home', () => {
  assert.deepEqual(dashboardGuard(route({ requiresStaff: true, permission: 'staff.manage' }), staff(['proposals.review'])), {
    name: 'DashboardHome',
  })
})

test('guard allows staff holding the permission', () => {
  assert.equal(dashboardGuard(route({ requiresStaff: true, permission: 'staff.manage' }), staff(['staff.manage'])), true)
  assert.equal(dashboardGuard(route({ requiresStaff: true }), staff()), true)
})
