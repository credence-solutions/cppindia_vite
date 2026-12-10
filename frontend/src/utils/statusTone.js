// Colour family for a status badge in the staff dashboard.
const TONES = {
  success: ['accepted', 'confirmed', 'sent', 'enabled', 'active'],
  danger: ['rejected', 'cancelled', 'withdrawn', 'failed', 'deactivated'],
  warning: ['maybe', 'pending_verification', 'sending', 'queued'],
  info: ['submitted', 'draft'],
}

const BY_STATUS = Object.fromEntries(
  Object.entries(TONES).flatMap(([tone, statuses]) => statuses.map((s) => [s, tone])),
)

export function statusTone(status) {
  return BY_STATUS[String(status ?? '').toLowerCase()] || 'neutral'
}
