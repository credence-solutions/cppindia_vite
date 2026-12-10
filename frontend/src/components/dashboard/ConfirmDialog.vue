<template>
  <div class="dash-dialog-backdrop" @keydown.esc="$emit('cancel')">
    <div role="dialog" aria-modal="true" :aria-labelledby="titleId" class="dash-dialog">
      <h2 :id="titleId" class="font-display text-lg font-bold text-ink">{{ title }}</h2>
      <div class="text-sm text-ink flex flex-col gap-3 leading-relaxed"><slot /></div>
      <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>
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
