<template>
  <div class="max-w-3xl">
    <h1 class="text-2xl font-semibold">Hello, {{ auth.user?.name }}</h1>
    <p class="text-ink-2 mt-1">Signed in as {{ auth.user?.email }} · role: {{ auth.user?.role }}</p>

    <h2 class="text-lg font-semibold mt-8 mb-3">Active sessions</h2>
    <p v-if="error" class="text-sm text-red-500" role="alert">{{ error }}</p>
    <p v-else-if="loading" class="text-sm text-ink-2" role="status">Loading…</p>
    <ul v-else class="flex flex-col gap-3">
      <li v-for="s in sessions" :key="s.public_id"
        class="bg-surface border border-wire-light rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div class="text-sm min-w-0">
          <p class="font-medium text-ink">
            {{ s.ip }}
            <span v-if="s.current" class="ml-2 text-xs text-green-600">This device</span>
          </p>
          <p class="text-ink-2 break-words">{{ s.user_agent }}</p>
          <p class="text-ink-2">Signed in {{ formatIst(s.created_at) }} · expires {{ formatIst(s.expires_at) }}</p>
        </div>
        <button v-if="!s.current" type="button" class="btn btn--outline" :disabled="revoking === s.public_id"
          @click="revoke(s.public_id)">Sign out</button>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { listSessions, revokeSession } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { errorText } from './authUi'

useHead({ title: 'Dashboard | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const sessions = ref([])
const loading = ref(true)
const error = ref('')
const revoking = ref('')

async function load() {
  try {
    sessions.value = await listSessions()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}

async function revoke(id) {
  revoking.value = id
  error.value = ''
  try {
    await revokeSession(id)
    await load()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    revoking.value = ''
  }
}

onMounted(load)
</script>
