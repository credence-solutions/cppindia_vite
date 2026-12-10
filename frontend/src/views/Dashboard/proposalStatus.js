export const STATUSES = [
  { value: 'submitted', label: 'Submitted' },
  { value: 'accepted', label: 'Accepted' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'maybe', label: 'Maybe' },
  { value: 'withdrawn', label: 'Withdrawn' },
]

export const statusLabel = (v) => STATUSES.find((s) => s.value === v)?.label ?? v

const FORMATS = { talk_60: 'Talk · 60 min', talk_30: 'Talk · 30 min', lightning: 'Lightning talk', workshop: 'Workshop' }
export const formatLabel = (v) => FORMATS[v] ?? v

export const levelLabel = (v) => (v ? v.charAt(0).toUpperCase() + v.slice(1) : '—')
