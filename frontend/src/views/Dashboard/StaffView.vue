<template>
  <div class="max-w-4xl">
    <h1 class="text-2xl font-semibold">Staff</h1>
    <p v-if="error" class="text-sm text-red-500 mt-4" role="alert">{{ error }}</p>
    <p v-if="notice" class="text-sm text-ink mt-4" role="status">{{ notice }}</p>
    <p v-if="loading" class="text-sm text-ink-2 mt-4" role="status">Loading…</p>

    <form :class="[cardClass, 'mt-6']" novalidate @submit.prevent="invite">
      <h2 class="text-lg font-semibold">Invite staff</h2>
      <label class="flex flex-col gap-1 text-sm">Name
        <input v-model="form.name" :class="inputClass" maxlength="200" required />
        <span v-if="fieldErrors.name" class="text-red-500">{{ fieldErrors.name }}</span>
      </label>
      <label class="flex flex-col gap-1 text-sm">Email
        <input v-model="form.email" type="email" :class="inputClass" required />
        <span v-if="fieldErrors.email" class="text-red-500">{{ fieldErrors.email }}</span>
      </label>
      <label class="flex flex-col gap-1 text-sm">Role
        <select v-model="form.role" :class="inputClass">
          <option v-for="r in ROLES" :key="r" :value="r">{{ r }}</option>
        </select>
        <span v-if="fieldErrors.role" class="text-red-500">{{ fieldErrors.role }}</span>
      </label>
      <p v-if="formError" class="text-sm text-red-500" role="alert">{{ formError }}</p>
      <button type="submit" class="btn btn--primary self-start" :disabled="inviting || !form.name.trim() || !form.email.trim()">
        {{ inviting ? 'Sending…' : 'Send invite' }}
      </button>
    </form>

    <ul class="flex flex-col gap-3 mt-6">
      <li v-for="u in staff" :key="u.id" class="bg-surface border border-wire-light rounded-xl p-4 flex flex-col gap-3">
        <div class="text-sm min-w-0">
          <p class="font-medium text-ink break-words">
            {{ u.name }} <span class="text-ink-2 font-normal">· {{ u.email }}</span>
            <span v-if="isSelf(u)" class="text-ink-2 font-normal">(you)</span>
          </p>
          <p class="text-ink-2">
            {{ u.role }} · {{ u.is_active ? 'active' : 'deactivated' }} ·
            2FA {{ u.totp_enabled ? 'enabled' : 'not set up' }} ·
            last login {{ u.last_login_at ? formatIst(u.last_login_at) : 'never' }}
          </p>
        </div>
        <div v-if="!isSelf(u)" class="flex flex-wrap items-center gap-2">
          <label class="text-sm flex items-center gap-2">Role
            <select :value="u.role" :class="inputClass" :disabled="busyId === u.id" @change="change(u, { role: $event.target.value })">
              <option v-for="r in ROLES" :key="r" :value="r">{{ r }}</option>
            </select>
          </label>
          <button type="button" class="btn btn--outline" :disabled="busyId === u.id"
            @click="u.is_active ? (dialog = { kind: 'deactivate', user: u }) : change(u, { is_active: true })">
            {{ u.is_active ? 'Deactivate' : 'Activate' }}
          </button>
          <button type="button" class="btn btn--outline" :disabled="busyId === u.id" @click="dialog = { kind: 'reset2fa', user: u }">Reset 2FA</button>
        </div>
        <p v-if="rowErrors[u.id]" class="text-sm text-red-500" role="alert">{{ rowErrors[u.id] }}</p>
      </li>
    </ul>

    <ConfirmDialog v-if="dialog?.kind === 'deactivate'" :title="`Deactivate ${dialog.user.name}?`"
      confirm-label="Deactivate" @confirm="confirmDialog" @cancel="dialog = null">
      <p>They are signed out everywhere and can no longer sign in until reactivated.</p>
    </ConfirmDialog>
    <ConfirmDialog v-if="dialog?.kind === 'reset2fa'" :title="`Reset 2FA for ${dialog.user.name}?`"
      confirm-label="Reset 2FA" @confirm="confirmDialog" @cancel="dialog = null">
      <p>Their password and authenticator are cleared, they are signed out everywhere, and a new invite is emailed to {{ dialog.user.email }}.</p>
    </ConfirmDialog>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { ApiError } from '@/services/api'
import ConfirmDialog from '@/components/dashboard/ConfirmDialog.vue'
import { listStaff, inviteStaff, updateStaff, resetStaff2fa } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { cardClass, errorText, inputClass } from './authUi'
import { splitApiError } from './formErrors'

useHead({ title: 'Staff | CppIndia', robots: 'noindex' })

const ROLES = ['moderator', 'admin']
const auth = useAuthStore()
const isSelf = (u) => u.id === auth.user?.id

const staff = ref([])
const loading = ref(true)
const error = ref('')
const notice = ref('')
const form = reactive({ name: '', email: '', role: 'moderator' })
const inviting = ref(false)
const formError = ref('')
const fieldErrors = reactive({})
const busyId = ref(null)
const rowErrors = reactive({})
const dialog = ref(null) // { kind: 'deactivate' | 'reset2fa', user }

async function load() {
  try {
    staff.value = await listStaff()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}

async function invite() {
  formError.value = ''
  notice.value = ''
  for (const k of Object.keys(fieldErrors)) delete fieldErrors[k]
  inviting.value = true
  try {
    await inviteStaff({ name: form.name.trim(), email: form.email.trim(), role: form.role })
    notice.value = `Invite sent to ${form.email.trim()}.`
    form.name = ''
    form.email = ''
    form.role = 'moderator'
    await load()
  } catch (e) {
    if (e instanceof ApiError && e.code === 'STAFF_EXISTS') {
      fieldErrors.email = errorText(e)
    } else {
      const { fields, message } = splitApiError(e)
      Object.assign(fieldErrors, fields)
      formError.value = message
    }
  } finally {
    inviting.value = false
  }
}

async function act(u, fn, okMessage) {
  busyId.value = u.id
  delete rowErrors[u.id]
  notice.value = ''
  try {
    await fn()
    if (okMessage) notice.value = okMessage
  } catch (e) {
    rowErrors[u.id] = errorText(e) // e.g. CANNOT_MODIFY_SELF / LAST_ADMIN, in the API's words
  } finally {
    busyId.value = null
    await load() // also resets a role select the API refused
  }
}

const change = (u, patch) => act(u, () => updateStaff(u.id, patch))
const reset2fa = (u) => act(u, () => resetStaff2fa(u.id), `2FA reset for ${u.name}; a new invite was emailed.`)

function confirmDialog() {
  const { kind, user } = dialog.value
  dialog.value = null
  if (kind === 'deactivate') change(user, { is_active: false })
  else reset2fa(user)
}

onMounted(load)
</script>
