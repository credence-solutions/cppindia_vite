export const STATUSES = [
  { value: 'submitted', label: 'Submitted' },
  { value: 'accepted', label: 'Accepted' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'maybe', label: 'Maybe' },
  { value: 'withdrawn', label: 'Withdrawn' },
]

export const statusLabel = (v) => STATUSES.find((s) => s.value === v)?.label ?? v
