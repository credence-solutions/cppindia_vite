import { ref } from 'vue'
import { FORMS_BACKEND } from '@/config/features'
import { getRegistrationStatus } from '@/services/api/public'

// status stays null when the backend is off or unreachable, so callers fall
// back to today's static behaviour.
export function useRegistrationStatus(eventId) {
  const status = ref(null)
  const loading = ref(FORMS_BACKEND)
  if (FORMS_BACKEND) {
    getRegistrationStatus(eventId)
      .then((r) => { status.value = r?.status ?? null })
      .catch(() => { status.value = null })
      .finally(() => { loading.value = false })
  }
  return { status, loading }
}
