<template>
  <div class="dash-page">
    <PageHeader title="Audit log" subtitle="Every sign-in and staff action, newest first. Entries can't be edited or deleted." />

    <p v-if="statsError" class="dash-alert dash-tone--danger" role="alert">{{ statsError }}</p>
    <div v-if="stats" class="grid grid-cols-1 sm:grid-cols-3 gap-4">
      <div v-for="t in tiles" :key="t.key" class="dash-stat">
        <span class="dash-stat__icon" :class="`dash-tone--${t.tone}`"><DashIcon :name="t.icon" :size="20" /></span>
        <div>
          <p class="dash-stat__value" :data-testid="`stat-${t.key}`">{{ stats[t.key] }}</p>
          <p class="dash-stat__label">{{ t.label }}</p>
        </div>
      </div>
    </div>

    <UiPanel title="Activity" flush>
      <template #actions>
        <form class="flex items-center gap-2" @submit.prevent="reload">
          <label class="sr-only" for="audit-action">Filter by action</label>
          <input id="audit-action" v-model="actionFilter" :class="inputClass" class="!py-2 sm:!w-60"
            placeholder="Filter by action, e.g. login.failed" />
          <button type="submit" class="btn btn--outline dash-btn-sm" :disabled="loading">Filter</button>
        </form>
      </template>
      <p v-if="error" class="px-5 pt-4 dash-field-error" role="alert">{{ error }}</p>
      <EmptyState v-if="!loading && !rows.length" title="No matching entries" icon="audit" />
      <div v-if="rows.length" class="dash-table-wrap">
        <table class="dash-table">
          <thead>
            <tr><th>When</th><th>Who</th><th>Action</th><th>Target</th><th>Details</th><th>IP</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.id" class="align-top">
              <td class="dash-muted whitespace-nowrap">{{ formatIst(r.created_at) }}</td>
              <td class="whitespace-nowrap">{{ r.staff_name || 'System' }}</td>
              <td><span class="dash-code">{{ r.action }}</span></td>
              <td class="dash-muted whitespace-nowrap" :title="r.target_id || ''">{{ targetText(r) }}</td>
              <td class="min-w-[12rem]">
                <span v-for="(v, k) in r.details || {}" :key="k" class="dash-kv">{{ k }}: <b>{{ fmt(v) }}</b></span>
              </td>
              <td class="dash-muted whitespace-nowrap">{{ r.ip || '' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="loading" class="px-5 py-4 text-sm text-ink-2" role="status">Loading…</p>
      <div v-if="nextBefore" class="px-5 py-4 border-t border-wire-light">
        <button type="button" class="btn btn--outline dash-btn-sm" :disabled="loading" @click="loadMore">Load more</button>
      </div>
    </UiPanel>

    <UiPanel v-if="canSuppress" title="Block an address" subtitle="A suppressed address never gets any email from CppIndia again (except staff emails).">
      <form class="flex flex-col sm:flex-row sm:items-end gap-3" novalidate @submit.prevent="suppress">
        <label class="dash-field flex-1">Email address
          <input v-model="suppressAddr" type="email" :class="inputClass" placeholder="name@example.com" />
        </label>
        <button type="submit" class="btn btn--outline dash-btn-sm" :disabled="suppressing || !suppressAddr.trim()">
          {{ suppressing ? 'Working…' : 'Suppress' }}
        </button>
      </form>
      <p v-if="suppressMsg" class="dash-alert mt-3" :class="suppressIsError ? 'dash-tone--danger' : 'dash-tone--success'" role="status">{{ suppressMsg }}</p>
    </UiPanel>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { listAudit, getEmailStats, suppressEmail } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import EmptyState from '@/components/dashboard/ui/EmptyState.vue'
import DashIcon from '@/components/dashboard/ui/DashIcon.vue'
import { errorText, inputClass } from './authUi'

useHead({ title: 'Audit log | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const canSuppress = computed(() => auth.can('announcement.send'))

const tiles = [
  { key: 'subscribed', label: 'Subscribed to announcements', icon: 'mail', tone: 'success' },
  { key: 'unsubscribed', label: 'Unsubscribed', icon: 'users', tone: 'neutral' },
  { key: 'suppressed', label: 'Suppressed (blocked)', icon: 'audit', tone: 'danger' },
]
const stats = ref(null)
const statsError = ref('')
const suppressAddr = ref('')
const suppressing = ref(false)
const suppressMsg = ref('')
const suppressIsError = ref(false)

async function loadStats() {
  try {
    stats.value = await getEmailStats()
  } catch (e) {
    statsError.value = errorText(e)
  }
}

async function suppress() {
  suppressing.value = true
  suppressMsg.value = ''
  suppressIsError.value = false
  try {
    const res = await suppressEmail(suppressAddr.value.trim())
    suppressMsg.value = `${res.email} is now suppressed.`
    suppressAddr.value = ''
    await Promise.all([loadStats(), reload()])
  } catch (e) {
    suppressIsError.value = true
    suppressMsg.value = errorText(e)
  } finally {
    suppressing.value = false
  }
}

const rows = ref([])
const nextBefore = ref(null)
const actionFilter = ref('')
const loading = ref(false)
const error = ref('')

async function fetchPage(before) {
  loading.value = true
  error.value = ''
  try {
    // next_before is an opaque cursor: handed back exactly as received
    const res = await listAudit({ action: actionFilter.value.trim() || undefined, before })
    rows.value = before ? rows.value.concat(res.items) : res.items
    nextBefore.value = res.next_before
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}

const reload = () => fetchPage(undefined)

// "staff_user · 3f2a9c1e" — UUIDs shortened for reading; the full id is in the tooltip.
const targetText = (r) => {
  if (!r.target_type) return '—'
  const id = /^[0-9a-f-]{36}$/.test(r.target_id || '') ? r.target_id.slice(0, 8) : r.target_id
  return `${r.target_type.replace(/_/g, ' ')} · ${id}`
}
const fmt = (v) => (v !== null && typeof v === 'object' ? JSON.stringify(v) : String(v))
const loadMore = () => fetchPage(nextBefore.value)

onMounted(() => {
  loadStats()
  reload()
})
</script>
