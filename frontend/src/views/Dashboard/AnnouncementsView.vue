<template>
  <div class="dash-page">
    <PageHeader title="Announcements" subtitle="Emails to people who opted in to CppIndia news. Every email gets an unsubscribe link.">
      <template v-if="!draft" #actions>
        <button type="button" class="btn btn--primary dash-btn-sm" @click="startNew">
          <DashIcon name="plus" :size="16" /> New announcement
        </button>
      </template>
    </PageHeader>

    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>
    <p v-if="notice" class="dash-alert dash-tone--success" role="status">{{ notice }}</p>

    <UiPanel v-if="draft" :title="draft.id ? 'Edit draft' : 'New announcement'"
      subtitle="Plain text only. Links are allowed only to approved domains.">
      <form class="grid grid-cols-1 lg:grid-cols-2 gap-6" novalidate @submit.prevent="saveDraft">
        <div class="flex flex-col gap-4">
          <label class="dash-field">Subject
            <input v-model="draft.subject" :class="inputClass" maxlength="120" required />
            <span class="text-xs font-normal text-ink-3 self-end">{{ charCount(draft.subject) }}/{{ SUBJECT_MAX }}</span>
            <span v-if="fieldErrors.subject" class="dash-field-error">{{ fieldErrors.subject }}</span>
          </label>
          <label class="dash-field">Body (plain text)
            <textarea v-model="draft.body_text" rows="10" maxlength="5000" :class="inputClass"></textarea>
            <span class="text-xs font-normal text-ink-3 self-end">{{ charCount(draft.body_text) }}/{{ BODY_MAX }}</span>
            <span v-if="fieldErrors.body_text" class="dash-field-error">{{ fieldErrors.body_text }}</span>
          </label>
        </div>
        <div class="flex flex-col gap-2">
          <p class="dash-field">Preview</p>
          <div class="dash-email-preview" data-testid="preview">
            <p class="text-xs text-ink-3">From: CppIndia &lt;noreply@cppindia.co.in&gt;</p>
            <p class="font-semibold text-ink mt-1 break-words">{{ draft.subject || 'Subject' }}</p>
            <p class="mt-3 text-sm text-ink break-words" style="white-space: pre-wrap">{{ draft.body_text }}</p>
            <p class="mt-4 pt-3 border-t border-wire-light text-xs text-ink-3">
              You are receiving this because you opted in to CppIndia announcements. Unsubscribe
            </p>
          </div>
        </div>
        <p v-if="formError" class="dash-alert dash-tone--danger lg:col-span-2" role="alert">{{ formError }}</p>
        <div class="flex flex-wrap gap-2 lg:col-span-2">
          <button type="button" class="btn btn--primary dash-btn-sm" :disabled="busy || !valid" @click="openSend">
            <DashIcon name="mail" :size="16" /> Send…
          </button>
          <button type="submit" class="btn btn--outline dash-btn-sm" :disabled="busy || !valid">{{ busy ? 'Working…' : 'Save draft' }}</button>
          <button type="button" class="btn btn--outline dash-btn-sm" :disabled="busy || !valid" @click="sendTest">Send test to myself</button>
          <button type="button" class="btn btn--outline dash-btn-sm" :disabled="busy" @click="draft = null">Close</button>
        </div>
      </form>
    </UiPanel>

    <UiPanel title="All announcements" flush>
      <p v-if="loading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
      <EmptyState v-else-if="!items.length" title="No announcements yet" icon="announcements" />
      <div v-for="a in items" :key="a.id" class="dash-row">
        <div class="flex items-start gap-3 min-w-0">
          <span class="dash-stat__icon" :class="a.status === 'sent' ? 'dash-tone--success' : 'dash-tone--info'">
            <DashIcon :name="a.status === 'sent' ? 'check' : 'announcements'" :size="18" />
          </span>
          <div class="min-w-0">
            <p class="text-sm font-semibold text-ink break-words">{{ a.subject }}</p>
            <p class="text-xs text-ink-2 mt-0.5">
              <template v-if="a.status === 'draft'">Would reach {{ a.recipient_count }} {{ a.recipient_count === 1 ? 'subscriber' : 'subscribers' }} now</template>
              <template v-else>{{ a.recipient_count }} {{ a.recipient_count === 1 ? 'recipient' : 'recipients' }}</template>
              <template v-if="a.sent_at"> · sent {{ formatIst(a.sent_at) }}</template>
              <template v-else> · created {{ formatIst(a.created_at) }}</template>
            </p>
          </div>
        </div>
        <div class="flex items-center gap-4">
          <StatusBadge :status="a.status" />
          <button type="button" class="dash-text-btn" @click="open(a)">{{ a.status === 'draft' ? 'Edit' : 'View' }}</button>
        </div>
      </div>
    </UiPanel>

    <UiPanel v-if="viewing" :title="viewing.subject" :subtitle="`Sent ${formatIst(viewing.sent_at)} to ${viewing.recipient_count} recipients`">
      <template #actions>
        <button type="button" class="dash-text-btn" @click="viewing = null">Close</button>
      </template>
      <p class="text-sm text-ink break-words" style="white-space: pre-wrap">{{ viewing.body_text }}</p>
    </UiPanel>

    <ConfirmDialog v-if="dialog" title="Send announcement?" confirm-label="Send to everyone" :busy="dialog.busy"
      :confirm-disabled="!isSendConfirmed(dialog.typed)" :error="dialog.error" @confirm="confirmSend" @cancel="dialog = null">
      <p class="font-medium" data-testid="recipients">{{ recipientsText(dialog.count, 'subscriber') }}</p>
      <p>It cannot be recalled once sent. Type SEND to confirm.</p>
      <input v-model="dialog.typed" :class="inputClass" aria-label="Type SEND to confirm" autocomplete="off" />
    </ConfirmDialog>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useHead } from '@/composables/useHead'
import { ApiError } from '@/services/api'
import {
  listAnnouncements, createAnnouncement, updateAnnouncement, getAnnouncement, testAnnouncement, sendAnnouncement,
} from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { charCount } from '@/utils/formRules'
import { isSendConfirmed, recipientsText } from '@/utils/dashboard'
import ConfirmDialog from '@/components/dashboard/ConfirmDialog.vue'
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import EmptyState from '@/components/dashboard/ui/EmptyState.vue'
import DashIcon from '@/components/dashboard/ui/DashIcon.vue'
import { errorText, inputClass } from './authUi'
import { splitApiError } from './formErrors'

useHead({ title: 'Announcements | CppIndia', robots: 'noindex' })

const SUBJECT_MAX = 120
const BODY_MAX = 5000

const items = ref([])
const loading = ref(true)
const error = ref('')
const notice = ref('')
const draft = ref(null)
const viewing = ref(null)
const busy = ref(false)
const formError = ref('')
const fieldErrors = reactive({})
const dialog = ref(null)

const valid = computed(
  () => draft.value && draft.value.subject.trim() && draft.value.body_text.trim()
    && charCount(draft.value.subject) <= SUBJECT_MAX && charCount(draft.value.body_text) <= BODY_MAX,
)

function clearErrors() {
  formError.value = ''
  for (const k of Object.keys(fieldErrors)) delete fieldErrors[k]
}

async function load() {
  try {
    items.value = await listAnnouncements()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}

function startNew() {
  clearErrors()
  notice.value = ''
  viewing.value = null
  draft.value = { id: null, subject: '', body_text: '' }
}

function open(a) {
  clearErrors()
  notice.value = ''
  viewing.value = null
  if (a.status === 'draft') {
    draft.value = { id: a.id, subject: a.subject, body_text: a.body_text }
  } else {
    // sent announcements are read-only: show them below the list, no actions
    draft.value = null
    viewing.value = a
  }
}

// Saves the draft (create or patch). Returns true on success.
async function persist() {
  clearErrors()
  const body = { subject: draft.value.subject.trim(), body_text: draft.value.body_text.trim() }
  try {
    const saved = draft.value.id ? await updateAnnouncement(draft.value.id, body) : await createAnnouncement(body)
    draft.value.id = saved.id
    await load()
    return true
  } catch (e) {
    const { fields, message } = splitApiError(e)
    Object.assign(fieldErrors, fields)
    formError.value = e instanceof ApiError && e.code === 'NOT_DRAFT' ? 'This announcement was already sent.' : message
    return false
  }
}

async function run(fn) {
  busy.value = true
  notice.value = ''
  try {
    await fn()
  } finally {
    busy.value = false
  }
}

const saveDraft = () => run(async () => {
  if (await persist()) notice.value = 'Draft saved.'
})

const sendTest = () => run(async () => {
  if (!(await persist())) return
  try {
    await testAnnouncement(draft.value.id)
    notice.value = 'Test email sent to your address.'
  } catch (e) {
    formError.value = errorText(e)
  }
})

const openSend = () => run(async () => {
  if (!(await persist())) return
  try {
    const fresh = await getAnnouncement(draft.value.id)
    dialog.value = { count: fresh.recipient_count, typed: '', busy: false, error: '' }
  } catch (e) {
    formError.value = errorText(e)
  }
})

async function confirmSend() {
  const d = dialog.value
  if (!isSendConfirmed(d.typed)) return
  d.busy = true
  d.error = ''
  try {
    const res = await sendAnnouncement(draft.value.id)
    dialog.value = null
    draft.value = null
    notice.value = `Announcement queued for ${res.recipients} subscriber(s).`
    await load()
  } catch (e) {
    d.error = errorText(e)
  } finally {
    d.busy = false
  }
}

onMounted(load)
</script>
