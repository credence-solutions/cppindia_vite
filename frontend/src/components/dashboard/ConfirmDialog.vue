<template>
  <div class="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" @keydown.esc="$emit('cancel')">
    <div role="dialog" aria-modal="true" :aria-labelledby="titleId"
      class="bg-surface border border-wire-light rounded-2xl p-5 sm:p-6 w-full max-w-md flex flex-col gap-4">
      <h2 :id="titleId" class="text-lg font-semibold">{{ title }}</h2>
      <div class="text-sm flex flex-col gap-3"><slot /></div>
      <p v-if="error" class="text-sm text-red-500" role="alert">{{ error }}</p>
      <div class="flex flex-wrap gap-3 justify-end">
        <button type="button" class="btn btn--outline" :disabled="busy" @click="$emit('cancel')">{{ cancelLabel }}</button>
        <button type="button" class="btn btn--primary" :disabled="busy || confirmDisabled" @click="$emit('confirm')">
          {{ busy ? 'Working…' : confirmLabel }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
defineProps({
  title: { type: String, required: true },
  confirmLabel: { type: String, default: 'Confirm' },
  cancelLabel: { type: String, default: 'Cancel' },
  busy: Boolean,
  confirmDisabled: Boolean,
  error: { type: String, default: '' },
})
defineEmits(['confirm', 'cancel'])
const titleId = `dlg-${Math.random().toString(36).slice(2, 8)}`
</script>
