<template>
  <div class="max-w-3xl">
    <RouterLink :to="{ name: 'DashboardProposals' }" class="text-sm text-ink-2 underline">Back to proposals</RouterLink>
    <p v-if="error" class="text-sm text-red-500 mt-4" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2 mt-4" role="status">Loading…</p>

    <template v-if="p">
      <h1 class="text-2xl font-semibold mt-2 break-words">{{ p.title }}</h1>
      <p class="text-ink-2 mt-1">
        {{ p.speaker_name }}<template v-if="p.email"> · {{ p.email }}</template>
        · {{ statusLabel(p.status) }}
      </p>

      <dl class="mt-6 grid grid-cols-1 sm:grid-cols-[10rem_1fr] gap-x-4 gap-y-3 text-sm">
        <dt class="text-ink-2">Format</dt><dd>{{ p.format }}</dd>
        <dt class="text-ink-2">Level</dt><dd>{{ p.level }}</dd>
        <dt class="text-ink-2">Topics</dt><dd>{{ topics }}</dd>
        <dt class="text-ink-2">Co-speakers</dt><dd class="whitespace-pre-wrap break-words">{{ p.co_speakers || '—' }}</dd>
        <dt class="text-ink-2">Previous talks</dt><dd class="break-all">{{ p.previous_talks_url || '—' }}</dd>
        <dt class="text-ink-2">Recording consent</dt><dd>{{ p.recording_consent ? 'Yes' : 'No' }}</dd>
        <dt class="text-ink-2">Submitted</dt><dd>{{ formatIst(p.created_at) }}</dd>
        <dt class="text-ink-2">Decision email</dt>
        <dd>{{ p.decision_notified_at ? `Sent ${formatIst(p.decision_notified_at)}` : 'Not sent' }}</dd>
        <dt class="text-ink-2">Abstract</dt><dd class="whitespace-pre-wrap break-words">{{ p.abstract }}</dd>
        <dt class="text-ink-2">Bio</dt><dd class="whitespace-pre-wrap break-words">{{ p.bio }}</dd>
      </dl>

      <section v-if="canDecide" class="mt-8">
        <h2 class="text-lg font-semibold mb-3">Decision</h2>
        <div class="flex flex-wrap gap-2">
          <button v-for="s in DECISIONS" :key="s.value" type="button" class="btn"
            :class="p.status === s.value ? 'btn--primary' : 'btn--outline'"
            :disabled="!!decideBlocked || deciding" @click="decide(s.value)">{{ s.label }}</button>
        </div>
        <p v-if="decideBlocked" class="text-sm text-ink-2 mt-2">{{ decideBlocked }}</p>
        <p v-if="decideError" class="text-sm text-red-500 mt-2" role="alert">{{ decideError }}</p>
      </section>

      <section class="mt-8">
        <h2 class="text-lg font-semibold mb-3">Notes</h2>
        <p v-if="!p.notes.length" class="text-sm text-ink-2">No notes yet.</p>
        <ul class="flex flex-col gap-3">
          <li v-for="(n, i) in p.notes" :key="i" class="bg-surface border border-wire-light rounded-xl p-3 text-sm">
            <p class="text-ink-2">{{ n.author_name }} · {{ formatIst(n.created_at) }}</p>
            <p class="whitespace-pre-wrap break-words mt-1">{{ n.body }}</p>
          </li>
        </ul>
        <form v-if="canNote" class="mt-4 flex flex-col gap-2" @submit.prevent="submitNote">
          <label class="text-sm text-ink-2" for="note-body">Add a note</label>
          <textarea id="note-body" v-model="noteBody" rows="3" maxlength="5000" :class="inputClass"></textarea>
          <p v-if="noteError" class="text-sm text-red-500" role="alert">{{ noteError }}</p>
          <button type="submit" class="btn btn--primary self-start" :disabled="noting || !noteBody.trim()">
            {{ noting ? 'Saving…' : 'Add note' }}
          </button>
        </form>
      </section>

      <div class="mt-8">
        <EmailHistory ref="history" related-type="proposal" :related-id="p.id" />
      </div>
    </template>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { getProposal, addNote, decideProposal } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import EmailHistory from '@/components/dashboard/EmailHistory.vue'
import { STATUSES, statusLabel } from './proposalStatus'
import { errorText, inputClass } from './authUi'

useHead({ title: 'Proposal | CppIndia', robots: 'noindex' })

const DECISIONS = STATUSES.filter((s) => ['accepted', 'rejected', 'maybe'].includes(s.value))

const route = useRoute()
const auth = useAuthStore()
const p = ref(null)
const loading = ref(true)
const error = ref('')
const history = ref(null)

const canDecide = computed(() => auth.can('proposal.decide'))
const canNote = computed(() => auth.can('proposal.note'))
const topics = computed(() => {
  const t = p.value?.topics
  return Array.isArray(t) ? t.join(', ') || '—' : t || '—'
})
const decideBlocked = computed(() => {
  if (p.value?.decision_notified_at) return 'The decision email has already been sent, so the status can no longer be changed.'
  if (p.value?.status === 'withdrawn') return 'This proposal was withdrawn by the speaker, so it cannot be decided.'
  return ''
})

const deciding = ref(false)
const decideError = ref('')
async function decide(status) {
  deciding.value = true
  decideError.value = ''
  try {
    await decideProposal(p.value.id, status)
    p.value = await getProposal(p.value.id)
  } catch (e) {
    decideError.value = errorText(e)
  } finally {
    deciding.value = false
  }
}

const noteBody = ref('')
const noting = ref(false)
const noteError = ref('')
async function submitNote() {
  noting.value = true
  noteError.value = ''
  try {
    await addNote(p.value.id, noteBody.value.trim())
    noteBody.value = ''
    p.value = await getProposal(p.value.id)
  } catch (e) {
    noteError.value = errorText(e)
  } finally {
    noting.value = false
  }
}

onMounted(async () => {
  try {
    p.value = await getProposal(route.params.id)
  } catch (e) {
    error.value = e.status === 404 ? 'Proposal not found.' : errorText(e)
  } finally {
    loading.value = false
  }
})
</script>
