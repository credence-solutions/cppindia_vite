import { ApiError } from '@/services/api'
import { cleanMessage } from '@/utils/formRules'

export const inputClass =
  'px-4 py-3 border border-wire rounded-md font-sans text-sm text-ink bg-canvas placeholder:text-ink-3 focus:outline-none focus:border-secondary focus:ring-2 focus:ring-primary/10 transition-colors'

export const cardClass = 'bg-surface border border-wire-light rounded-2xl p-5 sm:p-8 flex flex-col gap-4'

// Maps API failures to the message shown to staff (the API's own wording).
export function errorText(e) {
  if (!(e instanceof ApiError)) return 'Something went wrong. Please try again.'
  if (e.code === 'NETWORK_ERROR') return "Can't reach the CppIndia server. Please try again shortly."
  return cleanMessage(e.message)
}
