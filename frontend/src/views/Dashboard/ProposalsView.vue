<template>
  <div class="dash-page">
    <PageHeader title="Proposals" subtitle="Talk submissions from the Call for Speakers. Open one to read it, add notes or decide.">
      <template v-if="canNotify && proposals.length" #actions>
        <span class="text-sm text-ink-2">{{ selected.length }} selected</span>
        <button type="button" class="btn btn--primary dash-btn-sm" :disabled="!selected.length || sending" @click="confirming = true">
          <DashIcon name="mail" :size="16" /> Send decision emails
        </button>
      </template>
    </PageHeader>

    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>
    <div v-if="result" class="dash-alert dash-tone--success" role="status">
      Sent {{ result.sent.length }}, skipped {{ result.skipped.length }}.
    </div>

    <UiPanel flush>
      <div class="dash-panel__head">
        <div class="dash-toolbar">
          <label class="dash-field">CFP call
            <select v-model="cfp" :class="inputClass" class="sm:w-56" @change="load">
              <option value="">All CFP calls</option>
              <option v-for="c in cfpOptions" :key="c.slug" :value="c.slug">{{ c.title }}</option>
            </select>
          </label>
          <label class="dash-field">Status
            <select v-model="status" :class="inputClass" class="sm:w-44" @change="load">
              <option value="">All statuses</option>
              <option v-for="s in STATUSES" :key="s.value" :value="s.value">{{ s.label }}</option>
            </select>
          </label>
        </div>
        <p class="text-sm text-ink-2">{{ proposals.length }} {{ proposals.length === 1 ? 'proposal' : 'proposals' }}</p>
      </div>

      <p v-if="loading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
      <EmptyState v-else-if="!proposals.length && !error" title="No proposals match" text="Try another CFP call or status." icon="proposals" />

      <div v-else-if="proposals.length" class="dash-table-wrap">
        <table class="dash-table">
          <thead>
            <tr>
              <th v-if="canNotify" class="w-10"><span class="sr-only">Select</span></th>
              <th>Talk</th>
              <th>CFP call</th>
              <th>Format</th>
              <th>Status</th>
              <th>Notes</th>
              <th>Submitted</th>
              <th>Decision</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in proposals" :key="p.id">
              <td v-if="canNotify">
                <input v-model="selected" type="checkbox" :value="p.id" :aria-label="`Select ${p.title}`" />
              </td>
              <td class="min-w-[15rem]">
                <RouterLink :to="{ name: 'DashboardProposalDetail', params: { id: p.id } }" class="dash-link">{{ p.title }}</RouterLink>
                <p class="text-xs dash-muted mt-0.5">{{ p.speaker_name }} · {{ levelLabel(p.level) }}</p>
              </td>
              <td class="dash-muted whitespace-nowrap">{{ cfpTitle(p.cfp_slug) }}</td>
              <td class="dash-muted whitespace-nowrap">{{ formatLabel(p.format) }}</td>
              <td><StatusBadge :status="p.status" :label="statusLabel(p.status)" /></td>
              <td class="dash-muted">{{ p.notes_count }}</td>
              <td class="dash-muted whitespace-nowrap" :title="formatIst(p.created_at)">{{ formatIstDate(p.created_at) }}</td>
              <td class="whitespace-nowrap">
                <span v-if="p.decision_notified_at" :title="formatIst(p.decision_notified_at)"><StatusBadge status="sent" label="Sent" /></span>
                <span v-else class="dash-muted">—</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </UiPanel>

    <ConfirmDialog v-if="confirming" title="Send decision emails?" confirm-label="Send emails" :busy="sending"
      :confirm-disabled="summary.accepted + summary.rejected === 0" @cancel="confirming = false" @confirm="notify">
      <p>
        {{ summary.accepted }} accepted and {{ summary.rejected }} rejected
        {{ summary.accepted + summary.rejected === 1 ? 'speaker' : 'speakers' }} will be emailed.
        Proposals marked maybe (and any other status) are skipped: {{ summary.skipped }} of your selection.
      </p>
      <p class="text-ink-2">Each decision email is sent once; it cannot be undone.</p>
    </ConfirmDialog>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { listProposals, listCfps, notifyProposals } from '@/services/api/dashboard'
import { formatIst, formatIstDate } from '@/utils/ist'
import { summariseNotify } from '@/utils/dashboard'
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import EmptyState from '@/components/dashboard/ui/EmptyState.vue'
import DashIcon from '@/components/dashboard/ui/DashIcon.vue'
import ConfirmDialog from '@/components/dashboard/ConfirmDialog.vue'
import { STATUSES, statusLabel, formatLabel, levelLabel } from './proposalStatus'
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
const cfpTitle = (slug) => cfpOptions.value.find((c) => c.slug === slug)?.title ?? slug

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
