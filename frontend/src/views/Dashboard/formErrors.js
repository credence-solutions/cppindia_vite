import { ApiError } from '@/services/api'
import { cleanMessage } from '@/utils/formRules'
import { errorText } from './authUi'

// Splits an API failure into per-field messages and a general message.
export function splitApiError(e) {
  if (e instanceof ApiError && e.fields && Object.keys(e.fields).length) {
    const fields = {}
    for (const [k, v] of Object.entries(e.fields)) fields[k] = cleanMessage(Array.isArray(v) ? v[0] : v)
    return { fields, message: 'Please fix the highlighted fields.' }
  }
  return { fields: {}, message: errorText(e) }
}
