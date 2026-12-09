<template>
  <section>
    <h2 class="text-lg font-semibold mb-3">Email history</h2>
    <p v-if="error" class="text-sm text-red-500" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2" role="status">Loading…</p>
    <p v-else-if="!rows.length" class="text-sm text-ink-2">No emails sent yet.</p>
    <ul v-else class="flex flex-col gap-2">
      <li v-for="r in rows" :key="r.id"
        class="bg-surface border border-wire-light rounded-xl p-3 flex flex-wrap items-center justify-between gap-3 text-sm">
        <div class="min-w-0">
          <p class="font-medium text-ink">{{ r.template }} · {{ r.status }}</p>
          <p class="text-ink-2">{{ formatIst(r.created_at) }}</p>
          <p v-if="r.error" class="text-red-500 break-words">{{ r.error }}</p>
        </div>
        <button v-if="r.status === 'failed'" type="button" class="btn btn--outline"
          :disabled="resending === r.id" @click="resend(r.id)">
          {{ resending === r.id ? 'Resending…' : 'Resend' }}
        </button>
      </li>
    </ul>
  </section>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { getEmailLog, resendEmail } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { errorText } from '@/views/Dashboard/authUi'

const props = defineProps({
  relatedType: { type: String, required: true },
  relatedId: { type: [String, Number], required: true },
})

const rows = ref([])
const loading = ref(true)
const error = ref('')
const resending = ref(null)

async function load() {
  try {
    rows.value = await getEmailLog(props.relatedType, props.relatedId)
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}

async function resend(id) {
  resending.value = id
  error.value = ''
  try {
    await resendEmail(id)
    await load()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    resending.value = null
  }
}

defineExpose({ reload: load })
onMounted(load)
</script>
