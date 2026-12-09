<template>
  <div class="max-w-3xl">
    <RouterLink :to="{ name: 'DashboardEvents' }" class="text-sm text-ink-2 underline">Back to events</RouterLink>
    <p v-if="error" class="text-sm text-red-500 mt-4" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2 mt-4" role="status">Loading…</p>

    <template v-if="event">
      <h1 class="text-2xl font-semibold mt-2 break-words">{{ event.title }}</h1>
      <p class="text-ink-2 mt-1">
        {{ formatIst(event.starts_at) }} · {{ event.id }} ·
        registration {{ event.registration_enabled ? 'open' : 'closed' }}
      </p>
      <p v-if="notice" class="text-sm text-ink mt-3" role="status">{{ notice }}</p>

      <section v-if="canManage" class="mt-6 flex flex-wrap gap-3">
        <button type="button" class="btn btn--outline" :disabled="opening" @click="openNotice('reminder')">Send reminder</button>
        <button type="button" class="btn btn--outline" :disabled="opening" @click="openNotice('cancelled')">Cancel event</button>
      </section>

      <section v-if="canManage" class="mt-8">
        <h2 class="text-lg font-semibold mb-3">Settings</h2>
        <EventForm :initial="initialForm" :saving="saving" :field-errors="fieldErrors" :form-error="formError" @submit="save" />
      </section>

      <section class="mt-8">
        <div class="flex flex-wrap items-center justify-between gap-3 mb-3">
          <h2 class="text-lg font-semibold">Registrations ({{ regs.length }})</h2>
          <button v-if="canExport" type="button" class="btn btn--outline" :disabled="downloading" @click="downloadCsv">
            {{ downloading ? 'Preparing…' : 'Download CSV' }}
          </button>
        </div>
        <p v-if="csvError" class="text-sm text-red-500 mb-2" role="alert">{{ csvError }}</p>
        <p v-if="!regs.length" class="text-sm text-ink-2">No registrations yet.</p>
        <div v-else class="overflow-x-auto">
          <table class="w-full text-sm text-left">
            <thead class="text-ink-2">
              <tr><th class="py-2 pr-4">Name</th><th class="pr-4">Organisation</th><th class="pr-4">Level</th><th class="pr-4">Status</th><th>Registered</th></tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in regs" :key="i" class="border-t border-wire-light">
                <td class="py-2 pr-4 break-words">{{ r.name }}</td>
                <td class="pr-4 break-words">{{ r.organisation || '—' }}</td>
                <td class="pr-4">{{ r.experience_level || '—' }}</td>
                <td class="pr-4">{{ r.status }}</td>
                <td>{{ formatIst(r.created_at) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>

    <ConfirmDialog v-if="dialog" :title="dialogTitle" :confirm-label="dialogConfirm" :busy="dialog.busy"
      :error="dialog.error" @confirm="confirmNotice" @cancel="dialog = null">
      <p v-if="dialog.kind === 'updated'">The event time changed. Email registrants about the change?</p>
      <p v-else-if="dialog.kind === 'cancelled'">
        This closes registration and tells confirmed registrants the event is cancelled. It cannot be undone from here.
      </p>
      <p v-else>Send the reminder (with the join link) to everyone confirmed.</p>
      <p class="font-medium" data-testid="recipients">{{ recipientsText(dialog.count) }}</p>
    </ConfirmDialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { ApiError } from '@/services/api'
import {
  getEvent, listEvents, upsertEvent, listRegistrations, downloadRegistrationsCsv, sendReminder, notifyChange,
} from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { eventToForm, needsChangePrompt, recipientsText } from '@/utils/dashboard'
import EventForm from '@/components/dashboard/EventForm.vue'
import ConfirmDialog from '@/components/dashboard/ConfirmDialog.vue'
import { errorText } from './authUi'
import { splitApiError } from './formErrors'

useHead({ title: 'Event | CppIndia', robots: 'noindex' })

const route = useRoute()
const auth = useAuthStore()
const id = route.params.id
const canManage = computed(() => auth.can('event.manage'))
const canExport = computed(() => auth.can('registration.export'))

const event = ref(null)
const regs = ref([])
const initialForm = ref(null)
const loading = ref(true)
const error = ref('')
const notice = ref('')

async function loadEvent() {
  event.value = await getEvent(id)
  initialForm.value = eventToForm(event.value)
}
async function loadRegs() {
  regs.value = await listRegistrations(id)
}

const saving = ref(false)
const formError = ref('')
const fieldErrors = reactive({})

async function save({ payload }) {
  formError.value = ''
  notice.value = ''
  for (const k of Object.keys(fieldErrors)) delete fieldErrors[k]
  saving.value = true
  try {
    const result = await upsertEvent(id, payload)
    await loadEvent()
    notice.value = 'Saved.'
    if (needsChangePrompt(result)) dialog.value = { kind: 'updated', count: result.confirmed_count, busy: false, error: '' }
  } catch (e) {
    const { fields, message } = splitApiError(e)
    Object.assign(fieldErrors, fields)
    formError.value = message
  } finally {
    saving.value = false
  }
}

// --- reminder / change / cancel, all behind a live recipient count ---
const dialog = ref(null)
const opening = ref(false)
const dialogTitle = computed(
  () => ({ updated: 'Email registrants about the change?', cancelled: 'Cancel this event?', reminder: 'Send reminder?' })[dialog.value.kind],
)
const dialogConfirm = computed(
  () => ({ updated: 'Send update', cancelled: 'Cancel event and notify', reminder: 'Send reminder' })[dialog.value.kind],
)

async function liveCount() {
  const row = (await listEvents()).find((e) => e.id === id)
  return row ? row.counts.confirmed : 0
}

async function openNotice(kind) {
  opening.value = true
  error.value = ''
  notice.value = ''
  try {
    dialog.value = { kind, count: await liveCount(), busy: false, error: '' }
  } catch (e) {
    error.value = errorText(e)
  } finally {
    opening.value = false
  }
}

async function confirmNotice() {
  const d = dialog.value
  d.busy = true
  d.error = ''
  try {
    // A cancel notice also closes registration on the server: no separate PUT.
    if (d.kind === 'reminder') await sendReminder(id, d.count)
    else await notifyChange(id, d.kind, d.count)
    const sent = d.count
    dialog.value = null
    notice.value = {
      reminder: `Reminder queued for ${sent} registrant(s).`,
      updated: `Update queued for ${sent} registrant(s).`,
      cancelled: `Event cancelled; ${sent} registrant(s) will be notified.`,
    }[d.kind]
    await loadEvent()
  } catch (e) {
    if (e instanceof ApiError && e.code === 'RECIPIENTS_CHANGED') {
      try {
        d.count = await liveCount()
        d.error = `The number of confirmed registrations changed to ${d.count}. Review and confirm again.`
      } catch (e2) {
        d.error = errorText(e2)
      }
    } else {
      d.error = errorText(e)
    }
  } finally {
    d.busy = false
  }
}

// --- CSV ---
const downloading = ref(false)
const csvError = ref('')
async function downloadCsv() {
  downloading.value = true
  csvError.value = ''
  try {
    const { blob, filename } = await downloadRegistrationsCsv(id)
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename || `${id}-registrations.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (e) {
    csvError.value = errorText(e)
  } finally {
    downloading.value = false
  }
}

onMounted(async () => {
  try {
    await Promise.all([loadEvent(), loadRegs()])
  } catch (e) {
    error.value = e.status === 404 ? 'Event not found.' : errorText(e)
  } finally {
    loading.value = false
  }
})
</script>
