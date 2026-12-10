<template>
  <div class="dash-page">
    <PageHeader :title="`${greeting}, ${firstName}`" :subtitle="today" />

    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>

    <div v-if="stats.length" class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
      <StatCard v-for="s in stats" :key="s.label" v-bind="s" />
    </div>

    <div class="grid grid-cols-1 lg:grid-cols-5 gap-6">
      <UiPanel v-if="canProposals" title="Recent proposals" subtitle="The latest talk submissions" flush class="lg:col-span-3">
        <template #actions>
          <RouterLink :to="{ name: 'DashboardProposals' }" class="dash-text-btn">View all <DashIcon name="arrow" :size="14" /></RouterLink>
        </template>
        <p v-if="loading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
        <EmptyState v-else-if="!recentProposals.length" title="No proposals yet" icon="proposals" />
        <RouterLink v-for="p in recentProposals" :key="p.id" :to="{ name: 'DashboardProposalDetail', params: { id: p.id } }"
          class="dash-row hover:bg-canvas">
          <div class="min-w-0">
            <p class="text-sm font-semibold text-ink truncate">{{ p.title }}</p>
            <p class="text-xs text-ink-2 mt-0.5">{{ p.speaker_name }} · {{ formatIst(p.created_at) }}</p>
          </div>
          <StatusBadge :status="p.status" :label="statusLabel(p.status)" />
        </RouterLink>
      </UiPanel>

      <UiPanel v-if="canEvents" title="Upcoming events" subtitle="Registrations so far" flush class="lg:col-span-2">
        <template #actions>
          <RouterLink :to="{ name: 'DashboardEvents' }" class="dash-text-btn">All events <DashIcon name="arrow" :size="14" /></RouterLink>
        </template>
        <p v-if="loading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
        <EmptyState v-else-if="!upcoming.length" title="No upcoming events" icon="events" />
        <RouterLink v-for="e in upcoming" :key="e.id" :to="{ name: 'DashboardEventDetail', params: { id: e.id } }"
          class="dash-row hover:bg-canvas !flex-nowrap">
          <div class="dash-date shrink-0">
            <span class="dash-date__month">{{ month(eventDateIso(e)) }}</span>
            <span class="dash-date__day">{{ day(eventDateIso(e)) }}</span>
          </div>
          <div class="min-w-0 flex-1">
            <p class="text-sm font-semibold text-ink truncate">{{ e.title }}</p>
            <p class="text-xs text-ink-2 mt-0.5">
              <template v-if="e.settings">{{ e.settings.counts.confirmed }} confirmed<template v-if="e.settings.capacity"> of {{ e.settings.capacity }}</template></template>
              <template v-else>No online registration</template>
            </p>
            <div v-if="e.settings?.capacity" class="dash-progress mt-2">
              <span :style="{ width: `${Math.min(100, (e.settings.counts.confirmed / e.settings.capacity) * 100)}%` }" />
            </div>
          </div>
        </RouterLink>
      </UiPanel>
    </div>

    <UiPanel title="Your active sessions" subtitle="Devices signed in to this account" flush>
      <p v-if="sessionsError" class="px-5 py-4 text-sm text-error" role="alert">{{ sessionsError }}</p>
      <p v-else-if="sessionsLoading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
      <div v-for="s in sessions" v-else :key="s.public_id" class="dash-row !flex-nowrap">
        <span class="dash-stat__icon dash-tone--neutral"><DashIcon name="device" :size="18" /></span>
        <div class="min-w-0 flex-1 text-sm">
          <p class="font-medium text-ink">
            {{ browserName(s.user_agent) }} · {{ s.ip }}
            <StatusBadge v-if="s.current" class="ml-2" status="active" label="This device" />
          </p>
          <p class="text-xs text-ink-2 mt-0.5">Signed in {{ formatIst(s.created_at) }} · expires {{ formatIst(s.expires_at) }}</p>
        </div>
        <button v-if="!s.current" type="button" class="dash-text-btn is-danger shrink-0" :disabled="revoking === s.public_id"
          @click="revoke(s.public_id)">Sign out</button>
      </div>
    </UiPanel>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { listSessions, revokeSession, listProposals, listEvents } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { mergeEventLists, eventDateIso } from '@/utils/eventCatalog'
import eventsData from '@/data/events.json'
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import StatCard from '@/components/dashboard/ui/StatCard.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import EmptyState from '@/components/dashboard/ui/EmptyState.vue'
import DashIcon from '@/components/dashboard/ui/DashIcon.vue'
import { statusLabel } from './proposalStatus'
import { errorText } from './authUi'

useHead({ title: 'Dashboard | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const canProposals = computed(() => auth.can('proposal.view'))
const canEvents = computed(() => auth.can('registration.view'))

const proposals = ref([])
const events = ref([])
const loading = ref(true)
const error = ref('')
const sessions = ref([])
const sessionsLoading = ref(true)
const sessionsError = ref('')
const revoking = ref('')

const IST = 'Asia/Kolkata'
const now = new Date()
const hour = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: IST }).format(now))
const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
const today = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: IST }).format(now)
const firstName = computed(() => (auth.user?.name || '').split(/\s+/)[0] || 'there')

const month = (iso) => new Intl.DateTimeFormat('en-GB', { month: 'short', timeZone: IST }).format(new Date(iso))
const day = (iso) => new Intl.DateTimeFormat('en-GB', { day: 'numeric', timeZone: IST }).format(new Date(iso))

const recentProposals = computed(() =>
  [...proposals.value].sort((a, b) => b.created_at.localeCompare(a.created_at)).slice(0, 4),
)
const upcoming = computed(() =>
  events.value.filter((e) => !e.isPast).sort((a, b) => eventDateIso(a).localeCompare(eventDateIso(b))).slice(0, 4),
)

const stats = computed(() => {
  const out = []
  if (canProposals.value) {
    out.push({ label: 'Proposals', value: proposals.value.length, icon: 'proposals', tone: 'info',
      hint: 'Across all CFP calls', to: { name: 'DashboardProposals' } })
    out.push({ label: 'Awaiting decision', value: proposals.value.filter((p) => p.status === 'submitted').length,
      icon: 'clock', tone: 'warning', hint: 'Submitted, not yet decided', to: { name: 'DashboardProposals' } })
  }
  if (canEvents.value) {
    const up = events.value.filter((e) => !e.isPast)
    out.push({ label: 'Upcoming events', value: up.length, icon: 'events', tone: 'success',
      hint: 'In events.json, not yet over', to: { name: 'DashboardEvents' } })
    out.push({ label: 'Confirmed registrations', value: up.reduce((n, e) => n + (e.settings?.counts.confirmed ?? 0), 0),
      icon: 'users', tone: 'neutral', hint: 'For upcoming events', to: { name: 'DashboardEvents' } })
  }
  return out
})

function browserName(ua = '') {
  if (/Edg\//.test(ua)) return 'Edge'
  if (/Chrome\//.test(ua)) return 'Chrome'
  if (/Firefox\//.test(ua)) return 'Firefox'
  if (/Safari\//.test(ua)) return 'Safari'
  if (/curl\//.test(ua)) return 'Command line'
  return 'Browser'
}

async function loadSummary() {
  try {
    const [p, e] = await Promise.all([
      canProposals.value ? listProposals({}) : [],
      canEvents.value ? listEvents() : [],
    ])
    proposals.value = p
    // Events are listed from events.json; the API only adds registration settings and counts.
    events.value = canEvents.value ? mergeEventLists(eventsData, e).events : []
  } catch (err) {
    error.value = errorText(err)
  } finally {
    loading.value = false
  }
}

async function loadSessions() {
  try {
    sessions.value = await listSessions()
  } catch (e) {
    sessionsError.value = errorText(e)
  } finally {
    sessionsLoading.value = false
  }
}

async function revoke(id) {
  revoking.value = id
  sessionsError.value = ''
  try {
    await revokeSession(id)
    await loadSessions()
  } catch (e) {
    sessionsError.value = errorText(e)
  } finally {
    revoking.value = ''
  }
}

onMounted(() => {
  loadSummary()
  loadSessions()
})
</script>
