<template>
  <div class="w-full flex flex-col items-center">
    <AuthCard title="Accept your invite" subtitle="Set up your CppIndia staff account.">
      <p v-if="!token" class="text-sm text-ink-2" role="alert">This link isn't valid.</p>
      <p v-else-if="loading" class="text-sm text-ink-2" role="status">Loading…</p>
      <p v-else-if="loadError" class="dash-field-error" role="alert">{{ loadError }}</p>

      <p v-else-if="done" class="text-sm text-success" role="status">
        Your account is ready.
        <RouterLink :to="{ name: 'DashboardLogin' }" class="underline">Log in</RouterLink>
      </p>

      <form v-else class="flex flex-col gap-4" novalidate @submit.prevent="submit">
        <p class="text-sm text-ink-2">
          Welcome, <span class="font-medium text-ink">{{ info.name }}</span> ({{ info.email }}).
          <template v-if="info.totp_required">Scan the QR code with an authenticator app, then choose a password.</template>
          <template v-else>Choose a password for your account.</template>
        </p>
        <template v-if="info.totp_required">
          <img
            :src="'data:image/svg+xml;utf8,' + encodeURIComponent(info.totp_qr_svg)"
            alt="TOTP QR code"
            class="w-48 h-48 self-center bg-white p-2 rounded-md"
          />
          <p class="text-xs text-ink-2 break-all">
            Can't scan? Enter this key manually: <span class="font-mono text-ink">{{ secret }}</span>
          </p>
        </template>

        <div class="flex flex-col gap-2">
          <label for="i-password" class="text-sm font-medium text-ink">Password (at least 12 characters)</label>
          <input id="i-password" v-model="password" type="password" required minlength="12" autocomplete="new-password" :class="inputClass" />
        </div>
        <div class="flex flex-col gap-2">
          <label for="i-confirm" class="text-sm font-medium text-ink">Confirm password</label>
          <input id="i-confirm" v-model="confirm" type="password" required autocomplete="new-password" :class="inputClass" />
        </div>
        <div v-if="info.totp_required" class="flex flex-col gap-2">
          <label for="i-code" class="text-sm font-medium text-ink">6-digit code from the app</label>
          <input id="i-code" v-model="code" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="6" required :class="inputClass" />
        </div>
        <p v-if="error" class="dash-field-error" role="alert">{{ error }}</p>
        <button type="submit" class="btn btn--primary w-full justify-center" :disabled="sending">
          {{ sending ? 'Saving…' : 'Create my account' }}
        </button>
      </form>
    </AuthCard>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useHead } from '@/composables/useHead'
import { inviteStart, inviteAccept } from '@/services/api/dashboard'
import { inputClass, errorText } from './authUi'
import AuthCard from '@/components/dashboard/ui/AuthCard.vue'

useHead({ title: 'Accept invite | CppIndia', robots: 'noindex' })

const token = (useRoute().query.t || '').toString()

const loading = ref(!!token)
const loadError = ref('')
const info = ref(null)
const password = ref('')
const confirm = ref('')
const code = ref('')
const sending = ref(false)
const error = ref('')
const done = ref(false)

// The otpauth URI carries the shared secret; show it for manual entry.
const secret = computed(() => {
  try {
    return new URL(info.value.totp_uri).searchParams.get('secret') || info.value.totp_uri
  } catch {
    return info.value?.totp_uri || ''
  }
})

onMounted(async () => {
  if (!token) return
  try {
    info.value = await inviteStart(token)
  } catch (e) {
    loadError.value = errorText(e)
  } finally {
    loading.value = false
  }
})

async function submit() {
  if (sending.value) return
  error.value = ''
  if (password.value.length < 12) return void (error.value = 'Password must be at least 12 characters.')
  if (password.value !== confirm.value) return void (error.value = 'Passwords do not match.')
  if (info.value.totp_required && !/^\d{6}$/.test(code.value.trim())) return void (error.value = 'Enter the 6-digit code.')
  sending.value = true
  try {
    await inviteAccept(token, password.value, code.value.trim())
    done.value = true
  } catch (e) {
    error.value = errorText(e)
  } finally {
    sending.value = false
  }
}
</script>
