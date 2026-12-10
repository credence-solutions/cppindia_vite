<template>
  <div class="w-full flex flex-col items-center">
    <AuthCard title="Staff login" subtitle="Sign in to manage talks, events and announcements.">
      <p v-if="offline" class="text-sm font-medium text-red-500" role="alert">
        Can't reach the CppIndia server. Please try again shortly.
      </p>

      <form v-if="step === 'password'" class="flex flex-col gap-4" novalidate @submit.prevent="submitPassword">
        <div class="flex flex-col gap-2">
          <label for="l-email" class="text-sm font-medium text-ink">Email</label>
          <input id="l-email" v-model="email" type="email" required autocomplete="username" :class="inputClass" />
        </div>
        <div class="flex flex-col gap-2">
          <label for="l-password" class="text-sm font-medium text-ink">Password</label>
          <input id="l-password" v-model="password" type="password" required autocomplete="current-password" :class="inputClass" />
        </div>
        <p v-if="error" class="dash-field-error" role="alert">{{ error }}</p>
        <button type="submit" class="btn btn--primary w-full justify-center" :disabled="sending">
          {{ sending ? 'Checking…' : 'Continue' }}
        </button>
        <RouterLink :to="{ name: 'DashboardResetPassword' }" class="text-sm text-secondary text-center">Forgot your password?</RouterLink>
      </form>

      <form v-else class="flex flex-col gap-4" novalidate @submit.prevent="submitCode">
        <div class="flex flex-col gap-2">
          <label for="l-code" class="text-sm font-medium text-ink">6-digit code from your authenticator app</label>
          <input id="l-code" v-model="code" type="text" inputmode="numeric" autocomplete="one-time-code"
            maxlength="6" pattern="[0-9]{6}" required :class="inputClass" />
        </div>
        <p v-if="error" class="dash-field-error" role="alert">{{ error }}</p>
        <button type="submit" class="btn btn--primary w-full justify-center" :disabled="sending">
          {{ sending ? 'Verifying…' : 'Log in' }}
        </button>
        <button type="button" class="text-sm text-secondary" @click="backToPassword">Start over</button>
      </form>
    </AuthCard>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { ApiError } from '@/services/api'
import { safeNext } from '@/router/dashboardGuard'
import { inputClass, errorText } from './authUi'
import AuthCard from '@/components/dashboard/ui/AuthCard.vue'

useHead({ title: 'Staff login | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const offline = computed(() => route.query.offline === '1')
const step = ref('password')
const email = ref('')
const password = ref('')
const code = ref('')
const loginToken = ref('')
const sending = ref(false)
const error = ref('')

async function submitPassword() {
  if (sending.value) return
  error.value = ''
  if (!email.value.trim() || !password.value) {
    error.value = 'Enter your email and password.'
    return
  }
  sending.value = true
  try {
    loginToken.value = await auth.startLogin(email.value.trim(), password.value)
    password.value = ''
    if (!loginToken.value) {
      await router.replace(safeNext(route.query.next) || { name: 'DashboardHome' })
      return
    }
    step.value = 'code'
  } catch (e) {
    error.value = errorText(e)
  } finally {
    sending.value = false
  }
}

function backToPassword() {
  step.value = 'password'
  code.value = ''
  error.value = ''
}

async function submitCode() {
  if (sending.value) return
  error.value = ''
  if (!/^\d{6}$/.test(code.value.trim())) {
    error.value = 'Enter the 6-digit code.'
    return
  }
  sending.value = true
  try {
    await auth.completeTotp(loginToken.value, code.value.trim())
    await router.replace(safeNext(route.query.next) || { name: 'DashboardHome' })
  } catch (e) {
    const msg = errorText(e)
    // An expired login token can't be retried with a new code.
    if (e instanceof ApiError && e.code === 'LOGIN_EXPIRED') backToPassword()
    error.value = msg
  } finally {
    sending.value = false
  }
}
</script>
