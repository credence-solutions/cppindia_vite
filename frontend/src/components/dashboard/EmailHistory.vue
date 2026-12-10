<template>
  <UiPanel title="Email history" subtitle="Every email sent about this item" flush>
    <p v-if="error" class="px-5 py-4 dash-field-error" role="alert">{{ error }}</p>
    <p v-if="loading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
    <EmptyState v-else-if="!rows.length" title="No emails sent yet" icon="mail" />
    <div v-for="r in rows" v-else :key="r.id" class="dash-row">
      <div class="min-w-0 text-sm">
        <p class="font-medium text-ink">{{ templateName(r.template) }}</p>
        <p class="text-xs text-ink-2 mt-0.5">{{ formatIst(r.created_at) }}</p>
        <p v-if="r.error" class="dash-field-error break-words mt-1">{{ r.error }}</p>
      </div>
      <div class="flex items-center gap-3">
        <StatusBadge :status="r.status" />
        <button v-if="r.status === 'failed'" type="button" class="dash-text-btn"
          :disabled="resending === r.id" @click="resend(r.id)">
          {{ resending === r.id ? 'Resending…' : 'Resend' }}
        </button>
      </div>
    </div>
  </UiPanel>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { getEmailLog, resendEmail } from '@/services/api/dashboard'
import { formatIst } from '@/utils/ist'
import { errorText } from '@/views/Dashboard/authUi'
import UiPanel from './ui/UiPanel.vue'
import StatusBadge from './ui/StatusBadge.vue'
import EmptyState from './ui/EmptyState.vue'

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

// verify_proposal -> Verify proposal
const templateName = (t = '') => (t.charAt(0).toUpperCase() + t.slice(1)).replace(/_/g, ' ')
</script>
