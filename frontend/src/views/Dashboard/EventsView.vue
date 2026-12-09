<template>
  <div class="max-w-4xl">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-semibold">Events</h1>
      <button v-if="canManage && !creating" type="button" class="btn btn--primary" @click="creating = true">New event</button>
    </div>

    <p v-if="error" class="text-sm text-red-500 mt-4" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2 mt-4" role="status">Loading…</p>

    <div v-if="creating" class="mt-6">
      <h2 class="text-lg font-semibold mb-3">New event</h2>
      <EventForm id-editable cancellable submit-label="Create event" :saving="saving"
        :field-errors="fieldErrors" :form-error="formError" @submit="create" @cancel="creating = false" />
    </div>

    <ul class="flex flex-col gap-3 mt-6">
      <li v-for="e in events" :key="e.id"
        class="bg-surface border border-wire-light rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div class="text-sm min-w-0">
          <p class="font-medium text-ink">
            {{ e.title }}
            <span v-if="e.is_past" class="ml-2 text-xs px-2 py-0.5 rounded-full border border-wire text-ink-2">Past</span>
          </p>
          <p class="text-ink-2">{{ formatIst(e.starts_at) }}</p>
          <p class="text-ink-2">
            {{ e.counts.confirmed }} confirmed · {{ e.counts.pending }} pending · {{ e.counts.cancelled }} cancelled
            <template v-if="e.capacity"> · capacity {{ e.capacity }}</template>
            · registration {{ e.registration_enabled ? 'open' : 'closed' }}
          </p>
        </div>
        <RouterLink :to="{ name: 'DashboardEventDetail', params: { id: e.id } }" class="btn btn--outline">Open</RouterLink>
      </li>
    </ul>
    <p v-if="!loading && !events.length" class="text-sm text-ink-2 mt-4">No events yet.</p>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { listEvents, upsertEvent } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import EventForm from '@/components/dashboard/EventForm.vue'
import { errorText } from './authUi'
import { splitApiError } from './formErrors'

useHead({ title: 'Events | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const router = useRouter()
const canManage = computed(() => auth.can('event.manage'))
const events = ref([])
const loading = ref(true)
const error = ref('')
const creating = ref(false)
const saving = ref(false)
const formError = ref('')
const fieldErrors = reactive({})

async function create({ id, payload }) {
  formError.value = ''
  for (const k of Object.keys(fieldErrors)) delete fieldErrors[k]
  if (events.value.some((e) => e.id === id)) {
    formError.value = 'An event with this id already exists. Open it from the list to edit it.'
    return
  }
  saving.value = true
  try {
    await upsertEvent(id, payload)
    await router.push({ name: 'DashboardEventDetail', params: { id } })
  } catch (e) {
    const { fields, message } = splitApiError(e)
    Object.assign(fieldErrors, fields)
    formError.value = message
  } finally {
    saving.value = false
  }
}

onMounted(async () => {
  try {
    events.value = await listEvents()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
})
</script>
