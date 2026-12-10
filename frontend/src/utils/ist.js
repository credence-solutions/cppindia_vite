// IST is a fixed +05:30 with no DST, so conversion is plain arithmetic and
// never depends on the browser's timezone.
const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000
const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const pad = (n) => String(n).padStart(2, '0')

// '2027-01-14T19:00' (IST wall time) -> '2027-01-14T13:30:00.000Z'
// Empty input (an optional field left blank) -> null.
export function istInputToUtcIso(local) {
  if (!local) return null
  const [, y, mo, d, h, mi] = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(local)
  return new Date(Date.UTC(+y, +mo - 1, +d, +h, +mi) - IST_OFFSET_MS).toISOString()
}

// A Date whose UTC fields read as the IST wall clock.
const istWall = (iso) => new Date(new Date(iso).getTime() + IST_OFFSET_MS)

// '2027-01-14T13:30:00Z' -> '2027-01-14T19:00' (for <input type="datetime-local">)
export function utcIsoToIstInput(iso) {
  const t = istWall(iso)
  return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}T${pad(t.getUTCHours())}:${pad(t.getUTCMinutes())}`
}

// '2027-01-14T13:30:00Z' -> 'Thu, 14 Jan 2027, 7:00 PM IST'
export function formatIst(iso) {
  const t = istWall(iso)
  const h = t.getUTCHours()
  return `${DAYS[t.getUTCDay()]}, ${t.getUTCDate()} ${MONTHS[t.getUTCMonth()]} ${t.getUTCFullYear()}, ${h % 12 || 12}:${pad(t.getUTCMinutes())} ${h < 12 ? 'AM' : 'PM'} IST`
}

// "14 Jan 2027": the IST calendar date, for compact tables.
export function formatIstDate(iso) {
  const t = istWall(iso)
  return `${t.getUTCDate()} ${MONTHS[t.getUTCMonth()]} ${t.getUTCFullYear()}`
}
