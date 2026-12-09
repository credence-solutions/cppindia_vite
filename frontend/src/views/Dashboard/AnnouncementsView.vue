<template>
  <div class="max-w-4xl">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-semibold">Announcements</h1>
      <button v-if="!draft" type="button" class="btn btn--primary" @click="startNew">New announcement</button>
    </div>

    <p v-if="error" class="text-sm text-red-500 mt-4" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2 mt-4" role="status">Loading…</p>
    <p v-if="notice" class="text-sm text-ink mt-4" role="status">{{ notice }}</p>

    <form v-if="draft" :class="[cardClass, 'mt-6']" novalidate @submit.prevent="saveDraft">
      <h2 class="text-lg font-semibold">{{ draft.id ? 'Edit draft' : 'New announcement' }}</h2>
      <label class="flex flex-col gap-1 text-sm">Subject
        <input v-model="draft.subject" :class="inputClass" maxlength="120" required />
        <span class="text-ink-2">{{ charCount(draft.subject) }}/{{ SUBJECT_MAX }}</span>
        <span v-if="fieldErrors.subject" class="text-red-500">{{ fieldErrors.subject }}</span>
      </label>
      <label class="flex flex-col gap-1 text-sm">Body (plain text)
        <textarea v-model="draft.body_text" rows="10" maxlength="5000" :class="inputClass"></textarea>
        <span class="text-ink-2">{{ charCount(draft.body_text) }}/{{ BODY_MAX }}</span>
        <span v-if="fieldErrors.body_text" class="text-red-500">{{ fieldErrors.body_text }}</span>
      </label>
      <div>
        <p class="text-sm text-ink-2 mb-1">Preview (plain text; an unsubscribe footer is added automatically)</p>
        <div class="border border-wire-light rounded-md p-3 text-sm bg-canvas break-words" data-testid="preview">
          <p class="font-semibold">{{ draft.subject }}</p>
          <p class="mt-2" style="white-space: pre-wrap">{{ draft.body_text }}</p>
        </div>
      </div>
      <p v-if="formError" class="text-sm text-red-500" role="alert">{{ formError }}</p>
      <div class="flex flex-wrap gap-3">
        <button type="submit" class="btn btn--outline" :disabled="busy || !valid">{{ busy ? 'Working…' : 'Save draft' }}</button>
        <button type="button" class="btn btn--outline" :disabled="busy || !valid" @click="sendTest">Send test to myself</button>
        <button type="button" class="btn btn--primary" :disabled="busy || !valid" @click="openSend">Send…</button>
        <button type="button" class="btn btn--outline" :disabled="busy" @click="draft = null">Close</button>
      </div>
    </form>

    <h2 class="text-lg font-semibold mt-8 mb-3">All announcements</h2>
    <ul class="flex flex-col gap-3">
      <li v-for="a in items" :key="a.id"
        class="bg-surface border border-wire-light rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div class="text-sm min-w-0">
          <p class="font-medium text-ink break-words">{{ a.subject }}</p>
          <p class="text-ink-2">
            {{ a.status }}
            <template v-if="a.status === 'draft'"> · would reach {{ a.recipient_count }} now</template>
            <template v-else> · {{ a.recipient_count }} recipient(s)</template>
            <template v-if="a.sent_at"> · sent {{ formatIst(a.sent_at) }}</template>
            <template v-else> · created {{ formatIst(a.created_at) }}</template>
          </p>
        </div>
        <button type="button" class="btn btn--outline" @click="open(a)">{{ a.status === 'draft' ? 'Edit' : 'View' }}</button>
      </li>
    </ul>
    <p v-if="!loading && !items.length" class="text-sm text-ink-2 mt-2">No announcements yet.</p>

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
import { cardClass, errorText, inputClass } from './authUi'
import { splitApiError } from './formErrors'

useHead({ title: 'Announcements | CppIndia', robots: 'noindex' })

const SUBJECT_MAX = 120
const BODY_MAX = 5000

const items = ref([])
const loading = ref(true)
const error = ref('')
const notice = ref('')
const draft = ref(null)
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
  draft.value = { id: null, subject: '', body_text: '' }
}

function open(a) {
  clearErrors()
  notice.value = ''
  if (a.status === 'draft') {
    draft.value = { id: a.id, subject: a.subject, body_text: a.body_text }
  } else {
    // sent announcements are read-only: show them in the preview, no actions
    draft.value = null
    notice.value = `"${a.subject}" is ${a.status} and can no longer be edited.`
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
