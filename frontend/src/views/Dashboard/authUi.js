import { ApiError } from '@/services/api'

// Shared dashboard styles (see src/styles/dashboard.scss).
export const inputClass = 'dash-input'

export const labelClass = 'dash-field'

export const cardClass = 'dash-panel dash-panel__body flex flex-col gap-4'

// Maps API failures to the message shown to staff (the API's own wording).
export function errorText(e) {
  if (!(e instanceof ApiError)) return 'Something went wrong. Please try again.'
  if (e.code === 'NETWORK_ERROR') return "Can't reach the CppIndia server. Please try again shortly."
  return e.message
}
