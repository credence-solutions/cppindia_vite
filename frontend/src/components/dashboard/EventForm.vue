<template>
  <form class="grid grid-cols-1 sm:grid-cols-2 gap-4" novalidate @submit.prevent="submit">
    <p class="sm:col-span-2 text-xs text-ink-3">
      The title, date and time come from events.json. Edit that file to change them.
    </p>
    <label class="dash-field">Registration opens (IST, optional)
      <input v-model="form.registration_opens_at" type="datetime-local" :class="inputClass" />
      <span v-if="fieldErrors.registration_opens_at" class="dash-field-error">{{ fieldErrors.registration_opens_at }}</span>
    </label>
    <label class="dash-field">Registration closes (IST, optional)
      <input v-model="form.registration_closes_at" type="datetime-local" :class="inputClass" />
      <span v-if="fieldErrors.registration_closes_at" class="dash-field-error">{{ fieldErrors.registration_closes_at }}</span>
    </label>
    <label class="dash-field">Capacity (optional)
      <input v-model="form.capacity" type="number" min="1" :class="inputClass" />
      <span v-if="fieldErrors.capacity" class="dash-field-error">{{ fieldErrors.capacity }}</span>
    </label>
    <label class="dash-field">Join link (optional)
      <input v-model="form.join_url" type="url" :class="inputClass" maxlength="500" />
      <span v-if="fieldErrors.join_url" class="dash-field-error">{{ fieldErrors.join_url }}</span>
    </label>
    <label class="dash-field">Location
      <input v-model="form.location_text" :class="inputClass" maxlength="120" required />
      <span v-if="fieldErrors.location_text" class="dash-field-error">{{ fieldErrors.location_text }}</span>
    </label>
    <label class="dash-check sm:self-end sm:pb-3">
      <input v-model="form.registration_enabled" type="checkbox" /> Registration enabled
    </label>
    <p v-if="formError" class="dash-alert dash-tone--danger sm:col-span-2" role="alert">{{ formError }}</p>
    <div class="flex gap-3 sm:col-span-2">
      <button type="submit" class="btn btn--primary dash-btn-sm" :disabled="saving">{{ saving ? 'Saving…' : submitLabel }}</button>
      <button v-if="cancellable" type="button" class="btn btn--outline dash-btn-sm" :disabled="saving" @click="$emit('cancel')">Cancel</button>
    </div>
  </form>
</template>

<script setup>
import { reactive, watch } from 'vue'
import { blankEventForm, eventFormToPayload } from '@/utils/dashboard'
import { inputClass } from '@/views/Dashboard/authUi'

const props = defineProps({
  initial: { type: Object, default: null },
  saving: Boolean,
  submitLabel: { type: String, default: 'Save' },
  cancellable: Boolean,
  fieldErrors: { type: Object, default: () => ({}) },
  formError: { type: String, default: '' },
})
const emit = defineEmits(['submit', 'cancel'])

const form = reactive({ ...blankEventForm(), ...(props.initial || {}) })

watch(() => props.initial, (v) => v && Object.assign(form, v))

// Title and times are filled in by the parent from events.json.
function submit() {
  emit('submit', { payload: eventFormToPayload(form) })
}
</script>
