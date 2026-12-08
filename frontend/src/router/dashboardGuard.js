// Decides whether a /dashboard route may be entered. Pure: takes the target
// route and the auth store, returns true or a redirect location.
export function dashboardGuard(to, auth) {
  const metas = to.matched.map((r) => r.meta)
  if (metas.some((m) => m.public)) return true
  if (!auth.isStaff) return { name: 'DashboardLogin', query: { next: to.fullPath } }
  const permission = metas.map((m) => m.permission).find(Boolean)
  if (permission && !auth.can(permission)) return { name: 'DashboardHome' }
  return true
}
