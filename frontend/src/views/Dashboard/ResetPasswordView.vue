<template>
  <div class="w-full flex flex-col items-center">
    <AuthCard title="Reset password"
      :subtitle="token ? 'Choose a new password for your account.' : 'We will email you a link to choose a new password.'">
      <template v-if="!token">
        <p v-if="done" class="text-sm text-success" role="status">
          If that address belongs to a staff account, a reset link is on its way.
        </p>
        <form v-else class="flex flex-col gap-4" novalidate @submit.prevent="request">
          <div class="flex flex-col gap-2">
            <label for="r-email" class="text-sm font-medium text-ink">Email</label>
            <input id="r-email" v-model="email" type="email" required autocomplete="username" :class="inputClass" />
          </div>
          <p v-if="error" class="dash-field-error" role="alert">{{ error }}</p>
          <button type="submit" class="btn btn--primary w-full justify-center" :disabled="sending">
            {{ sending ? 'Sending…' : 'Send reset link' }}
          </button>
        </form>
      </template>

      <template v-else>
        <p v-if="done" class="text-sm text-success" role="status">
          Password updated.
          <RouterLink :to="{ name: 'DashboardLogin' }" class="underline">Log in</RouterLink>
        </p>
        <form v-else class="flex flex-col gap-4" novalidate @submit.prevent="confirmReset">
          <div class="flex flex-col gap-2">
            <label for="r-password" class="text-sm font-medium text-ink">New password (at least 12 characters)</label>
            <input id="r-password" v-model="password" type="password" required minlength="12" autocomplete="new-password" :class="inputClass" />
          </div>
          <div class="flex flex-col gap-2">
            <label for="r-confirm" class="text-sm font-medium text-ink">Confirm password</label>
            <input id="r-confirm" v-model="confirm" type="password" required autocomplete="new-password" :class="inputClass" />
          </div>
          <p v-if="error" class="dash-field-error" role="alert">{{ error }}</p>
          <button type="submit" class="btn btn--primary w-full justify-center" :disabled="sending">
            {{ sending ? 'Saving…' : 'Set new password' }}
          </button>
        </form>
      </template>
    </AuthCard>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { useHead } from '@/composables/useHead'
import { resetRequest, resetConfirm } from '@/services/api/dashboard'
import { inputClass, errorText } from './authUi'
import AuthCard from '@/components/dashboard/ui/AuthCard.vue'

useHead({ title: 'Reset password | CppIndia', robots: 'noindex' })

const token = (useRoute().query.t || '').toString()

const email = ref('')
const password = ref('')
const confirm = ref('')
const sending = ref(false)
const error = ref('')
const done = ref(false)

async function run(fn) {
  if (sending.value) return
  error.value = ''
  sending.value = true
  try {
    await fn()
    done.value = true
  } catch (e) {
    error.value = errorText(e)
  } finally {
    sending.value = false
  }
}

function request() {
  if (!email.value.trim()) return void (error.value = 'Enter your email.')
  return run(() => resetRequest(email.value.trim()))
}

function confirmReset() {
  if (password.value.length < 12) return void (error.value = 'Password must be at least 12 characters.')
  if (password.value !== confirm.value) return void (error.value = 'Passwords do not match.')
  return run(() => resetConfirm(token, password.value))
}
</script>
