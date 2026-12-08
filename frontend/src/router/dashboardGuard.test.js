import { test } from 'node:test'
import assert from 'node:assert/strict'
import { dashboardGuard, loadFailureRedirect, safeNext } from './dashboardGuard.js'
import dashboardRoutes from './dashboardRoutes.js'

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

test('dashboard routes: layout is noindex, public children are marked public, others require staff', () => {
  assert.equal(dashboardRoutes.length, 1)
  const [root] = dashboardRoutes
  assert.equal(root.path, '/dashboard')
  assert.equal(root.meta.robots, 'noindex')
  const names = root.children.map((c) => c.name)
  for (const n of ['DashboardHome', 'DashboardLogin', 'DashboardAcceptInvite', 'DashboardResetPassword']) {
    assert.ok(names.includes(n), n)
  }
  for (const child of root.children) {
    assert.ok(child.meta, `${child.name} has meta`)
    if (['DashboardLogin', 'DashboardAcceptInvite', 'DashboardResetPassword'].includes(child.name)) {
      assert.equal(child.meta.public, true, child.name)
    } else {
      assert.equal(child.meta.requiresStaff, true, child.name)
    }
  }
})

test('loadMe failure: public routes proceed, others go to login flagged offline', () => {
  assert.equal(loadFailureRedirect(route({ public: true })), true)
  assert.deepEqual(loadFailureRedirect(route({ requiresStaff: true }, '/dashboard/proposals')), {
    name: 'DashboardLogin',
    query: { offline: '1' },
  })
})

test('safeNext only accepts dashboard paths', () => {
  assert.equal(safeNext('/dashboard'), '/dashboard')
  assert.equal(safeNext('/dashboard/proposals?x=1'), '/dashboard/proposals?x=1')
  for (const bad of ['/dashboardx', '//evil.com', 'https://evil.com/dashboard', '/', '', undefined, null, '/x/dashboard']) {
    assert.equal(safeNext(bad), null, String(bad))
  }
})
