<template>
  <span class="dash-badge" :class="`dash-tone--${tone || statusTone(status)}`">{{ label || humanise(status) }}</span>
</template>

<script setup>
import { statusTone } from '@/utils/statusTone'

defineProps({
  status: { type: String, default: '' },
  // Override the text (defaults to the status with underscores as spaces).
  label: { type: String, default: '' },
  // Override the colour family.
  tone: { type: String, default: '' },
})

function humanise(s) {
  const text = String(s || '').replace(/_/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}
</script>
