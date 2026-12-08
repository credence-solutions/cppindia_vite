import { createApiClient } from './client.js'
import { useAuthStore } from '@/stores/auth'

export { ApiError } from './client.js'

// The store is resolved lazily: Pinia isn't active when this module loads.
export const api = createApiClient({
  getCsrfToken: () => useAuthStore().csrfToken,
  onUnauthorized: () => useAuthStore().reset(),
})
