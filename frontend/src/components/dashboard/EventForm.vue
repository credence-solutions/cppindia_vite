<template>
  <form :class="cardClass" novalidate @submit.prevent="submit">
    <label v-if="idEditable" class="flex flex-col gap-1 text-sm">Event id
      <input v-model="id" :class="inputClass" maxlength="100" required />
      <span class="text-ink-2">Must match the event id in events.json (lowercase letters, digits and hyphens).</span>
      <span v-if="idError" class="text-red-500">{{ idError }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Title
      <input v-model="form.title" :class="inputClass" maxlength="150" required />
      <span v-if="fieldErrors.title" class="text-red-500">{{ fieldErrors.title }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Starts (IST)
      <input v-model="form.starts_at" type="datetime-local" :class="inputClass" required />
      <span v-if="fieldErrors.starts_at" class="text-red-500">{{ fieldErrors.starts_at }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Ends (IST)
      <input v-model="form.ends_at" type="datetime-local" :class="inputClass" required />
      <span v-if="fieldErrors.ends_at" class="text-red-500">{{ fieldErrors.ends_at }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Registration opens (IST, optional)
      <input v-model="form.registration_opens_at" type="datetime-local" :class="inputClass" />
      <span v-if="fieldErrors.registration_opens_at" class="text-red-500">{{ fieldErrors.registration_opens_at }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Registration closes (IST, optional)
      <input v-model="form.registration_closes_at" type="datetime-local" :class="inputClass" />
      <span v-if="fieldErrors.registration_closes_at" class="text-red-500">{{ fieldErrors.registration_closes_at }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Capacity (optional)
      <input v-model="form.capacity" type="number" min="1" :class="inputClass" />
      <span v-if="fieldErrors.capacity" class="text-red-500">{{ fieldErrors.capacity }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Join link (optional)
      <input v-model="form.join_url" type="url" :class="inputClass" maxlength="500" />
      <span v-if="fieldErrors.join_url" class="text-red-500">{{ fieldErrors.join_url }}</span>
    </label>
    <label class="flex flex-col gap-1 text-sm">Location
      <input v-model="form.location_text" :class="inputClass" maxlength="120" required />
      <span v-if="fieldErrors.location_text" class="text-red-500">{{ fieldErrors.location_text }}</span>
    </label>
    <label class="flex items-center gap-2 text-sm">
      <input v-model="form.registration_enabled" type="checkbox" /> Registration enabled
    </label>
    <p v-if="formError" class="text-sm text-red-500" role="alert">{{ formError }}</p>
    <div class="flex gap-3">
      <button type="submit" class="btn btn--primary" :disabled="saving">{{ saving ? 'Saving…' : submitLabel }}</button>
      <button v-if="cancellable" type="button" class="btn btn--outline" :disabled="saving" @click="$emit('cancel')">Cancel</button>
    </div>
  </form>
</template>

<script setup>
import { reactive, ref, watch } from 'vue'
import { blankEventForm, eventFormToPayload } from '@/utils/dashboard'
import { cardClass, inputClass } from '@/views/Dashboard/authUi'

const props = defineProps({
  initial: { type: Object, default: null },
  idEditable: Boolean,
  saving: Boolean,
  submitLabel: { type: String, default: 'Save' },
  cancellable: Boolean,
  fieldErrors: { type: Object, default: () => ({}) },
  formError: { type: String, default: '' },
})
const emit = defineEmits(['submit', 'cancel'])

const form = reactive({ ...blankEventForm(), ...(props.initial || {}) })
const id = ref('')
const idError = ref('')

watch(() => props.initial, (v) => v && Object.assign(form, v))

function submit() {
  idError.value = ''
  if (props.idEditable && !/^[a-z0-9-]{3,100}$/.test(id.value.trim())) {
    idError.value = 'Use 3 to 100 lowercase letters, digits or hyphens.'
    return
  }
  emit('submit', { id: id.value.trim(), payload: eventFormToPayload(form) })
}
</script>
