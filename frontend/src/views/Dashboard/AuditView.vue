<template>
  <div class="max-w-5xl">
    <h1 class="text-2xl font-semibold">Audit log</h1>

    <section class="mt-6">
      <h2 class="text-lg font-semibold mb-3">Email subscriptions</h2>
      <p v-if="statsError" class="text-sm text-red-500" role="alert">{{ statsError }}</p>
      <div v-if="stats" class="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <div v-for="t in tiles" :key="t.key" class="bg-surface border border-wire-light rounded-xl p-4">
          <p class="text-2xl font-semibold" :data-testid="`stat-${t.key}`">{{ stats[t.key] }}</p>
          <p class="text-sm text-ink-2">{{ t.label }}</p>
        </div>
      </div>

      <form v-if="canSuppress" class="mt-4 flex flex-col sm:flex-row sm:items-end gap-3" novalidate @submit.prevent="suppress">
        <label class="flex flex-col gap-1 text-sm flex-1">Mark address as suppressed
          <input v-model="suppressAddr" type="email" :class="inputClass" placeholder="name@example.com" />
        </label>
        <button type="submit" class="btn btn--outline" :disabled="suppressing || !suppressAddr.trim()">
          {{ suppressing ? 'Working…' : 'Suppress' }}
        </button>
      </form>
      <p v-if="suppressMsg" class="text-sm mt-2" :class="suppressIsError ? 'text-red-500' : 'text-ink'" role="status">{{ suppressMsg }}</p>
    </section>

    <section class="mt-8">
      <div class="flex flex-wrap items-end justify-between gap-3 mb-3">
        <h2 class="text-lg font-semibold">Activity</h2>
        <label class="flex flex-col gap-1 text-sm">Action
          <input v-model="actionFilter" :class="inputClass" placeholder="e.g. event.upsert" @keyup.enter="reload" />
        </label>
        <button type="button" class="btn btn--outline" :disabled="loading" @click="reload">Filter</button>
      </div>
      <p v-if="error" class="text-sm text-red-500" role="alert">{{ error }}</p>
      <div class="overflow-x-auto">
        <table class="w-full text-sm text-left">
          <thead class="text-ink-2">
            <tr><th class="py-2 pr-4">When</th><th class="pr-4">Who</th><th class="pr-4">Action</th><th class="pr-4">Target</th><th class="pr-4">Details</th><th>IP</th></tr>
          </thead>
          <tbody>
            <tr v-for="r in rows" :key="r.id" class="border-t border-wire-light align-top">
              <td class="py-2 pr-4 whitespace-nowrap">{{ formatIst(r.created_at) }}</td>
              <td class="pr-4">{{ r.staff_name || 'system' }}</td>
              <td class="pr-4 font-mono">{{ r.action }}</td>
              <td class="pr-4 break-all">{{ r.target_type ? `${r.target_type}:${r.target_id}` : '—' }}</td>
              <td class="pr-4 font-mono text-xs break-all">{{ r.details ? JSON.stringify(r.details) : '' }}</td>
              <td>{{ r.ip || '' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-if="loading" class="text-sm text-ink-2 mt-3" role="status">Loading…</p>
      <p v-else-if="!rows.length" class="text-sm text-ink-2 mt-3">No matching entries.</p>
      <button v-if="nextBefore" type="button" class="btn btn--outline mt-4" :disabled="loading" @click="loadMore">Load more</button>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { listAudit, getEmailStats, suppressEmail } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { errorText, inputClass } from './authUi'

useHead({ title: 'Audit log | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const canSuppress = computed(() => auth.can('announcement.send'))

const tiles = [
  { key: 'subscribed', label: 'Subscribed' },
  { key: 'unsubscribed', label: 'Unsubscribed' },
  { key: 'suppressed', label: 'Suppressed' },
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
const loadMore = () => fetchPage(nextBefore.value)

onMounted(() => {
  loadStats()
  reload()
})
</script>
