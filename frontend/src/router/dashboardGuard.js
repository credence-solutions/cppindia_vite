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

// Used when /auth/me failed for a reason other than 401 (server down, 5xx):
// public dashboard pages still open, everything else goes to login with a flag
// the login page renders as "can't reach the server".
export function loadFailureRedirect(to) {
  if (to.matched.some((r) => r.meta.public)) return true
  return { name: 'DashboardLogin', query: { offline: '1' } }
}

// ?next is honoured only for dashboard paths, so login can't be used as an
// open redirect ("/dashboardx", "//evil.com" and absolute URLs are rejected).
export function safeNext(next) {
  const n = Array.isArray(next) ? next[0] : next
  if (typeof n !== 'string') return null
  return /^\/dashboard(?:[/?#]|$)/.test(n) ? n : null
}
