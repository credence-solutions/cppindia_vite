<template>
  <div class="dash-page">
    <PageHeader title="Staff" subtitle="Admins and moderators who can sign in to this dashboard." />

    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>
    <p v-if="notice" class="dash-alert dash-tone--success" role="status">{{ notice }}</p>

    <UiPanel title="Invite a team member" subtitle="They get an email with a link to set their password.">
      <form class="grid grid-cols-1 sm:grid-cols-[1fr_1fr_10rem_auto] gap-4 items-start" novalidate @submit.prevent="invite">
        <label class="dash-field">Name
          <input v-model="form.name" :class="inputClass" maxlength="200" required />
          <span v-if="fieldErrors.name" class="dash-field-error">{{ fieldErrors.name }}</span>
        </label>
        <label class="dash-field">Email
          <input v-model="form.email" type="email" :class="inputClass" required />
          <span v-if="fieldErrors.email" class="dash-field-error">{{ fieldErrors.email }}</span>
        </label>
        <label class="dash-field">Role
          <select v-model="form.role" :class="inputClass">
            <option v-for="r in ROLES" :key="r" :value="r">{{ roleLabel(r) }}</option>
          </select>
          <span v-if="fieldErrors.role" class="dash-field-error">{{ fieldErrors.role }}</span>
        </label>
        <button type="submit" class="btn btn--primary dash-btn-sm sm:mt-[1.6rem] justify-center"
          :disabled="inviting || !form.name.trim() || !form.email.trim()">
          <DashIcon name="mail" :size="16" /> {{ inviting ? 'Sending…' : 'Send invite' }}
        </button>
        <p v-if="formError" class="dash-alert dash-tone--danger sm:col-span-4" role="alert">{{ formError }}</p>
      </form>
    </UiPanel>

    <UiPanel :title="`Team (${staff.length})`" flush>
      <p v-if="loading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
      <div v-else class="dash-table-wrap">
        <table class="dash-table">
          <thead>
            <tr><th>Member</th><th>Role</th><th>Status</th><th>Last sign-in</th><th class="text-right">Actions</th></tr>
          </thead>
          <tbody>
            <tr v-for="u in staff" :key="u.id">
              <td class="min-w-[14rem]">
                <div class="flex items-center gap-3">
                  <span class="dash-avatar !w-8 !h-8 !text-xs">{{ initials(u.name) }}</span>
                  <div class="min-w-0">
                    <p class="font-semibold text-ink break-words">{{ u.name }}
                      <span v-if="isSelf(u)" class="text-xs font-normal text-ink-3">(you)</span></p>
                    <p class="text-xs dash-muted break-all">{{ u.email }}</p>
                  </div>
                </div>
                <p v-if="rowErrors[u.id]" class="dash-field-error mt-2" role="alert">{{ rowErrors[u.id] }}</p>
              </td>
              <td>
                <select v-if="!isSelf(u)" :value="u.role" :class="inputClass" class="!py-1.5 !w-36" :aria-label="`Role for ${u.name}`"
                  :disabled="busyId === u.id" @change="change(u, { role: $event.target.value })">
                  <option v-for="r in ROLES" :key="r" :value="r">{{ roleLabel(r) }}</option>
                </select>
                <StatusBadge v-else :status="u.role" :label="roleLabel(u.role)" :tone="u.role === 'admin' ? 'info' : 'neutral'" />
              </td>
              <td>
                <StatusBadge v-if="!u.is_active" status="deactivated" />
                <StatusBadge v-else-if="u.invite_pending" status="invited" label="Invite pending" tone="warning" />
                <StatusBadge v-else status="active" />
              </td>
              <td class="dash-muted whitespace-nowrap">{{ u.last_login_at ? formatIst(u.last_login_at) : 'Never' }}</td>
              <td class="text-right whitespace-nowrap">
                <div v-if="!isSelf(u)" class="inline-flex items-center gap-4">
                  <button type="button" class="dash-text-btn" :class="{ 'is-danger': u.is_active }" :disabled="busyId === u.id"
                    @click="u.is_active ? (dialog = { kind: 'deactivate', user: u }) : change(u, { is_active: true })">
                    {{ u.is_active ? 'Deactivate' : 'Activate' }}
                  </button>
                  <button type="button" class="dash-text-btn" :disabled="busyId === u.id" @click="dialog = { kind: 'reset2fa', user: u }">Reset 2FA</button>
                </div>
                <span v-else class="text-xs text-ink-3">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </UiPanel>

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
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import DashIcon from '@/components/dashboard/ui/DashIcon.vue'
import { errorText, inputClass } from './authUi'
import { splitApiError } from './formErrors'

const roleLabel = (r) => (r === 'admin' ? 'Admin' : 'Moderator')
const initials = (name = '') => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('')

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
