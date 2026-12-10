<template>
  <div class="dash-page">
    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2" role="status">Loading…</p>

    <template v-if="p">
      <PageHeader :title="p.title" :back="{ to: { name: 'DashboardProposals' }, label: 'All proposals' }">
        <template #subtitle>
          <span class="inline-flex flex-wrap items-center gap-2">
            <StatusBadge :status="p.status" :label="statusLabel(p.status)" />
            <span>{{ p.speaker_name }}<template v-if="p.email"> · {{ p.email }}</template></span>
          </span>
        </template>
      </PageHeader>

      <div class="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        <div class="lg:col-span-2 flex flex-col gap-6">
          <UiPanel title="Abstract">
            <p class="text-sm text-ink whitespace-pre-wrap break-words leading-relaxed">{{ p.abstract }}</p>
          </UiPanel>
          <UiPanel title="About the speaker">
            <p class="text-sm text-ink whitespace-pre-wrap break-words leading-relaxed">{{ p.bio }}</p>
          </UiPanel>

          <UiPanel title="Notes" subtitle="Internal only. Never emailed to the speaker.">
            <p v-if="!p.notes.length" class="text-sm text-ink-2">No notes yet.</p>
            <ul v-else class="flex flex-col gap-4">
              <li v-for="(n, i) in p.notes" :key="i" class="flex gap-3">
                <span class="dash-avatar !w-8 !h-8 !text-xs">{{ initials(n.author_name) }}</span>
                <div class="min-w-0 text-sm">
                  <p><span class="font-semibold text-ink">{{ n.author_name }}</span>
                    <span class="text-ink-3 text-xs ml-2">{{ formatIst(n.created_at) }}</span></p>
                  <p class="text-ink whitespace-pre-wrap break-words mt-1">{{ n.body }}</p>
                </div>
              </li>
            </ul>
            <form v-if="canNote" class="mt-5 pt-5 border-t border-wire-light flex flex-col gap-2" @submit.prevent="submitNote">
              <label class="dash-field" for="note-body">Add a note</label>
              <textarea id="note-body" v-model="noteBody" rows="3" maxlength="2000" :class="inputClass"></textarea>
              <p v-if="noteError" class="dash-field-error" role="alert">{{ noteError }}</p>
              <button type="submit" class="btn btn--primary dash-btn-sm self-start" :disabled="noting || !noteBody.trim()">
                {{ noting ? 'Saving…' : 'Add note' }}
              </button>
            </form>
          </UiPanel>

          <EmailHistory ref="history" related-type="proposal" :related-id="p.id" />
        </div>

        <div class="flex flex-col gap-6">
          <UiPanel v-if="canDecide" title="Decision" subtitle="Choosing a decision sends no email.">
            <div class="grid grid-cols-3 gap-2">
              <button v-for="s in DECISIONS" :key="s.value" type="button" class="btn dash-btn-sm justify-center"
                :class="p.status === s.value ? 'btn--primary' : 'btn--outline'"
                :disabled="!!decideBlocked || deciding" @click="decide(s.value)">{{ s.label }}</button>
            </div>
            <p v-if="decideBlocked" class="text-sm text-ink-2 mt-3">{{ decideBlocked }}</p>
            <p v-if="decideError" class="dash-field-error mt-3" role="alert">{{ decideError }}</p>
          </UiPanel>

          <UiPanel title="Details">
            <dl class="dash-details">
              <dt>Format</dt><dd>{{ formatLabel(p.format) }}</dd>
              <dt>Level</dt><dd>{{ levelLabel(p.level) }}</dd>
              <dt>Topics</dt><dd>{{ topics }}</dd>
              <dt>Co-speakers</dt><dd class="whitespace-pre-wrap break-words">{{ p.co_speakers || '—' }}</dd>
              <dt>Previous talks</dt><dd class="break-all">{{ p.previous_talks_url || '—' }}</dd>
              <dt>Recording</dt><dd>{{ p.recording_consent ? 'Consent given' : 'No consent' }}</dd>
              <dt>Submitted</dt><dd>{{ formatIst(p.created_at) }}</dd>
              <dt>Decision email</dt>
              <dd>{{ p.decision_notified_at ? `Sent ${formatIst(p.decision_notified_at)}` : 'Not sent' }}</dd>
            </dl>
          </UiPanel>
        </div>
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
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import { STATUSES, statusLabel, formatLabel, levelLabel } from './proposalStatus'
import { errorText, inputClass } from './authUi'

useHead({ title: 'Proposal | CppIndia', robots: 'noindex' })

const initials = (name = '') => name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('')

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
