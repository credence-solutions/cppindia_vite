<template>
  <div class="dash-page">
    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2" role="status">Loading…</p>

    <template v-if="!loading && (jsonEvent || event)">
      <PageHeader :title="jsonEvent?.title || event.title" :back="{ to: { name: 'DashboardEvents' }, label: 'All events' }">
        <template #subtitle>
          <span class="inline-flex flex-wrap items-center gap-2">
            <StatusBadge v-if="!event" status="none" label="No online registration" tone="neutral" />
            <StatusBadge v-else :status="event.registration_enabled ? 'enabled' : 'disabled'"
              :label="event.registration_enabled ? 'Registration open' : 'Registration off'" />
            <span>{{ schedule ? formatIst(schedule.starts_at) : event ? formatIst(event.starts_at) : formatIstDate(eventDateIso(jsonEvent)) }}</span>
            <span v-if="jsonEvent?.speaker">· {{ jsonEvent.speaker }}</span>
            <span class="font-mono text-xs text-ink-3">{{ id }}</span>
          </span>
        </template>
        <template v-if="canManage && event" #actions>
          <button type="button" class="btn btn--outline dash-btn-sm" :disabled="opening" @click="openNotice('reminder')">
            <DashIcon name="mail" :size="16" /> Send reminder
          </button>
          <button type="button" class="btn btn--outline dash-btn-sm" :disabled="opening" @click="openNotice('cancelled')">Cancel event</button>
        </template>
      </PageHeader>

      <p v-if="notice" class="dash-alert dash-tone--success" role="status">{{ notice }}</p>
      <p v-if="!jsonEvent" class="dash-alert dash-tone--warning" role="status">
        This id is not in events.json, so the event is not on the website. Add it to events.json to list it.
      </p>
      <p v-else-if="outOfSync" class="dash-alert dash-tone--warning" role="status">
        The title or time in events.json changed since these settings were saved
        (saved: {{ event.title }}, {{ formatIst(event.starts_at) }}). Press Save below to update it.
      </p>

      <UiPanel v-if="jsonEvent?.topic || jsonEvent?.description" title="About this event">
        <p v-if="jsonEvent.topic" class="text-sm font-semibold text-ink">{{ jsonEvent.topic }}</p>
        <p v-if="jsonEvent.description" class="text-sm text-ink-2 mt-2 leading-relaxed">{{ jsonEvent.description }}</p>
      </UiPanel>

      <UiPanel v-if="!event" title="Online registration" subtitle="This event doesn't take registrations on the website yet.">
        <p v-if="!schedule" class="text-sm text-ink-2">
          events.json has no time for this event (add "time", e.g. "19:00 IST"), so online registration can't be set up.
        </p>
        <p v-else-if="!canManage" class="text-sm text-ink-2">An admin can turn on online registration for this event.</p>
        <template v-else>
          <p class="text-sm text-ink-2 mb-4">Choose the settings below and save to open registration on the website.</p>
          <EventForm :initial="initialForm" :saving="saving" :field-errors="fieldErrors" :form-error="formError"
            submit-label="Set up registration" @submit="save" />
        </template>
      </UiPanel>

      <template v-if="event">
      <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard label="Confirmed" :value="countOf('confirmed')" icon="check" tone="success"
          :hint="event.capacity ? `of ${event.capacity} seats` : 'No seat limit'" />
        <StatCard label="Pending" :value="countOf('pending_verification')" icon="clock" tone="warning" hint="Not yet verified" />
        <StatCard label="Cancelled" :value="countOf('cancelled')" icon="users" tone="danger" hint="Gave up their seat" />
        <StatCard label="Location" :value="event.location_text" icon="events" tone="info"
          :hint="event.join_url ? 'Join link set' : 'No join link yet'" />
      </div>

      <UiPanel :title="`Registrations (${regs.length})`" subtitle="Email addresses are only in the CSV export." flush>
        <template v-if="canExport" #actions>
          <button type="button" class="btn btn--outline dash-btn-sm" :disabled="downloading" @click="downloadCsv">
            <DashIcon name="download" :size="16" /> {{ downloading ? 'Preparing…' : 'Download CSV' }}
          </button>
        </template>
        <p v-if="csvError" class="px-5 pt-4 dash-field-error" role="alert">{{ csvError }}</p>
        <EmptyState v-if="!regs.length" title="No registrations yet" icon="users" />
        <div v-else class="dash-table-wrap">
          <table class="dash-table">
            <thead>
              <tr><th>Name</th><th>Organisation</th><th>Level</th><th>Status</th><th>Registered</th></tr>
            </thead>
            <tbody>
              <tr v-for="(r, i) in regs" :key="i">
                <td class="font-medium break-words">{{ r.name }}</td>
                <td class="dash-muted break-words">{{ r.organisation || '—' }}</td>
                <td class="dash-muted">{{ levelLabel(r.experience_level) }}</td>
                <td><StatusBadge :status="r.status" /></td>
                <td class="dash-muted whitespace-nowrap" :title="formatIst(r.created_at)">{{ formatIstDate(r.created_at) }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </UiPanel>

      <UiPanel v-if="canManage" title="Registration settings" subtitle="Times are in IST. If the event time changed, saving offers to email registrants.">
        <EventForm :initial="initialForm" :saving="saving" :field-errors="fieldErrors" :form-error="formError" @submit="save" />
      </UiPanel>
      </template>
    </template>
    <p v-if="!loading && !jsonEvent && !event && !error" class="dash-alert dash-tone--danger" role="alert">Event not found.</p>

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
import { formatIst, formatIstDate } from '@/utils/ist'
import { eventToForm, blankEventForm, needsChangePrompt, recipientsText } from '@/utils/dashboard'
import { jsonEventSchedule, scheduleDiffers, eventDateIso } from '@/utils/eventCatalog'
import eventsData from '@/data/events.json'
import EventForm from '@/components/dashboard/EventForm.vue'
import ConfirmDialog from '@/components/dashboard/ConfirmDialog.vue'
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatCard from '@/components/dashboard/ui/StatCard.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import EmptyState from '@/components/dashboard/ui/EmptyState.vue'
import DashIcon from '@/components/dashboard/ui/DashIcon.vue'
import { levelLabel } from './proposalStatus'
import { errorText } from './authUi'
import { splitApiError } from './formErrors'

useHead({ title: 'Event | CppIndia', robots: 'noindex' })

const route = useRoute()
const auth = useAuthStore()
const id = route.params.id
// The website's entry for this event (title, time, speaker); null if the id isn't in events.json.
const jsonEvent = eventsData.find((e) => e.id === id) ?? null
const schedule = jsonEvent ? jsonEventSchedule(jsonEvent) : null
const canManage = computed(() => auth.can('event.manage'))
const canExport = computed(() => auth.can('registration.export'))

const event = ref(null)
const regs = ref([])
const countOf = (status) => regs.value.filter((r) => r.status === status).length
const initialForm = ref(null)
const loading = ref(true)
const error = ref('')
const notice = ref('')

const outOfSync = computed(() => scheduleDiffers(event.value, schedule))

// No settings row yet (404) is normal for an events.json event: show the set-up form.
async function loadEvent() {
  try {
    event.value = await getEvent(id)
    initialForm.value = eventToForm(event.value)
  } catch (e) {
    if (e.status !== 404) throw e
    event.value = null
    initialForm.value = { ...blankEventForm(), location_text: jsonEvent?.location || 'Online' }
  }
}
async function loadRegs() {
  regs.value = event.value ? await listRegistrations(id) : []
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
    // Title and times always come from events.json (or stay as saved for an id not in it).
    const fixed = schedule ?? { title: event.value.title, starts_at: event.value.starts_at, ends_at: event.value.ends_at }
    const result = await upsertEvent(id, { ...payload, ...fixed })
    await loadEvent()
    await loadRegs()
    notice.value = 'Saved.'
    if (needsChangePrompt(result)) dialog.value = { kind: 'updated', count: result.confirmed_count, busy: false, error: '' }
  } catch (e) {
    const { fields, message } = splitApiError(e)
    // title/starts_at/ends_at have no field here: they come from events.json.
    const fromJson = ['title', 'starts_at', 'ends_at'].filter((k) => fields[k]).map((k) => `events.json ${k}: ${fields[k]}`)
    Object.assign(fieldErrors, fields)
    formError.value = [message, ...fromJson].filter(Boolean).join(' ')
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
    await loadEvent()
    await loadRegs()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
})
</script>
