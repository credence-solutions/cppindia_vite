<template>
  <div class="max-w-6xl">
    <h1 class="text-2xl font-semibold">Proposals</h1>

    <div class="flex flex-wrap gap-3 mt-4">
      <label class="flex flex-col gap-1 text-sm text-ink-2">CFP
        <select v-model="cfp" :class="inputClass" @change="load">
          <option value="">All CFP calls</option>
          <option v-for="c in cfpOptions" :key="c.slug" :value="c.slug">{{ c.title }}</option>
        </select>
      </label>
      <label class="flex flex-col gap-1 text-sm text-ink-2">Status
        <select v-model="status" :class="inputClass" @change="load">
          <option value="">All statuses</option>
          <option v-for="s in STATUSES" :key="s.value" :value="s.value">{{ s.label }}</option>
        </select>
      </label>
    </div>

    <p v-if="error" class="text-sm text-red-500 mt-4" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2 mt-4" role="status">Loading…</p>
    <p v-else-if="!proposals.length && !error" class="text-sm text-ink-2 mt-4">No proposals match.</p>

    <div v-if="canNotify && proposals.length" class="mt-4 flex flex-wrap items-center gap-3">
      <button type="button" class="btn btn--primary" :disabled="!selected.length || sending" @click="confirming = true">
        Send decision emails
      </button>
      <span class="text-sm text-ink-2">{{ selected.length }} selected</span>
    </div>

    <div v-if="result" class="mt-4 bg-surface border border-wire-light rounded-xl p-4 text-sm" role="status">
      Sent {{ result.sent.length }}, skipped {{ result.skipped.length }}.
    </div>

    <div v-if="proposals.length" class="mt-4 overflow-x-auto">
      <table class="w-full text-sm text-left">
        <thead class="text-ink-2">
          <tr>
            <th v-if="canNotify" class="p-2"><span class="sr-only">Select</span></th>
            <th class="p-2">Title</th>
            <th class="p-2">Speaker</th>
            <th class="p-2">CFP</th>
            <th class="p-2">Format</th>
            <th class="p-2">Level</th>
            <th class="p-2">Status</th>
            <th class="p-2">Notes</th>
            <th class="p-2">Submitted</th>
            <th class="p-2">Decision email</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in proposals" :key="p.id" class="border-t border-wire-light">
            <td v-if="canNotify" class="p-2">
              <input v-model="selected" type="checkbox" :value="p.id" :aria-label="`Select ${p.title}`" />
            </td>
            <td class="p-2">
              <RouterLink :to="{ name: 'DashboardProposalDetail', params: { id: p.id } }" class="font-medium text-ink underline">{{ p.title }}</RouterLink>
            </td>
            <td class="p-2">{{ p.speaker_name }}</td>
            <td class="p-2">{{ p.cfp_slug }}</td>
            <td class="p-2">{{ p.format }}</td>
            <td class="p-2">{{ p.level }}</td>
            <td class="p-2">{{ statusLabel(p.status) }}</td>
            <td class="p-2">{{ p.notes_count }}</td>
            <td class="p-2">{{ formatIst(p.created_at) }}</td>
            <td class="p-2">{{ p.decision_notified_at ? `Sent ${formatIst(p.decision_notified_at)}` : '—' }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="confirming" class="fixed inset-0 bg-black/50 flex items-center justify-center p-4 z-50"
      role="dialog" aria-modal="true" aria-labelledby="notify-title">
      <div class="bg-surface rounded-2xl p-6 max-w-md w-full flex flex-col gap-4">
        <h2 id="notify-title" class="text-lg font-semibold">Send decision emails?</h2>
        <p class="text-sm">
          {{ summary.accepted }} accepted and {{ summary.rejected }} rejected
          {{ summary.accepted + summary.rejected === 1 ? 'speaker' : 'speakers' }} will be emailed.
          Proposals marked maybe (and any other status) are skipped: {{ summary.skipped }} of your selection.
        </p>
        <p class="text-sm text-ink-2">Each decision email is sent once; it cannot be undone.</p>
        <div class="flex gap-3 justify-end">
          <button type="button" class="btn btn--outline" @click="confirming = false">Cancel</button>
          <button type="button" class="btn btn--primary" :disabled="sending || summary.accepted + summary.rejected === 0" @click="notify">
            {{ sending ? 'Sending…' : 'Send emails' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { listProposals, listCfps, notifyProposals } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { summariseNotify } from '@/utils/dashboard'
import { STATUSES, statusLabel } from './proposalStatus'
import { errorText, inputClass } from './authUi'

useHead({ title: 'Proposals | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const canNotify = computed(() => auth.can('proposal.notify'))

const cfps = ref([])
const cfp = ref('')
const status = ref('')
const proposals = ref([])
const selected = ref([])
const loading = ref(true)
const error = ref('')
const confirming = ref(false)
const sending = ref(false)
const result = ref(null)

// cfp.manage can list every call; otherwise fall back to the slugs seen in the first load.
const seenSlugs = ref([])
const cfpOptions = computed(() =>
  cfps.value.length ? cfps.value : seenSlugs.value.map((slug) => ({ slug, title: slug })),
)

const summary = computed(() => summariseNotify(proposals.value, selected.value))

async function load() {
  loading.value = true
  error.value = ''
  selected.value = []
  try {
    proposals.value = await listProposals({ cfp: cfp.value, status: status.value })
    if (!seenSlugs.value.length) seenSlugs.value = [...new Set(proposals.value.map((p) => p.cfp_slug))]
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}

async function notify() {
  sending.value = true
  error.value = ''
  try {
    result.value = await notifyProposals(selected.value)
    confirming.value = false
    await load()
  } catch (e) {
    confirming.value = false
    error.value = errorText(e)
  } finally {
    sending.value = false
  }
}

onMounted(async () => {
  // Titles for the CFP filter need cfp.manage; others see slugs.
  if (auth.can('cfp.manage')) {
    try {
      cfps.value = await listCfps()
    } catch {
      cfps.value = []
    }
  }
  await load()
})
</script>
