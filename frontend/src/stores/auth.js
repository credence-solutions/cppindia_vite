import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '@/services/api'

// Staff session. The CSRF token lives in memory only, never in web storage.
export const useAuthStore = defineStore('auth', () => {
  const user = ref(null)
  const csrfToken = ref(null)
  const loaded = ref(false)

  const isStaff = computed(() => !!user.value)
  const can = (permission) => !!user.value && user.value.permissions.includes(permission)

  function reset() {
    user.value = null
    csrfToken.value = null
  }

  async function loadMe() {
    try {
      const { csrf_token, ...me } = await api.get('/auth/me')
      user.value = me
      csrfToken.value = csrf_token
    } catch (e) {
      if (e.status !== 401) throw e
      reset()
    } finally {
      loaded.value = true
    }
  }

  function setSession(res) {
    user.value = res.user
    csrfToken.value = res.csrf_token
    loaded.value = true
  }

  // Returns the login token for the 2FA step, or null when the server logged us in
  // straight away (2FA switched off with `auth.require_totp`).
  async function startLogin(email, password) {
    const res = await api.post('/auth/login', { email, password })
    if (res.step === 'done') {
      setSession(res)
      return null
    }
    return res.login_token
  }

  async function completeTotp(loginToken, code) {
    setSession(await api.post('/auth/totp', { login_token: loginToken, code }))
  }

  async function logout() {
    try {
      await api.post('/auth/logout')
    } finally {
      reset()
    }
  }

  return { user, csrfToken, loaded, isStaff, can, loadMe, startLogin, completeTotp, logout, reset }
})
