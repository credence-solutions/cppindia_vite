<template>
  <component :is="to ? RouterLink : 'div'" :to="to || undefined" class="dash-stat" :class="{ 'dash-stat--link': to }">
    <span class="dash-stat__icon" :class="`dash-tone--${tone}`"><DashIcon :name="icon" :size="20" /></span>
    <div class="min-w-0">
      <p class="dash-stat__value">{{ value }}</p>
      <p class="dash-stat__label">{{ label }}</p>
      <p v-if="hint" class="dash-stat__hint">{{ hint }}</p>
    </div>
  </component>
</template>

<script setup>
import { RouterLink } from 'vue-router'
import DashIcon from './DashIcon.vue'

defineProps({
  label: { type: String, required: true },
  value: { type: [Number, String], required: true },
  icon: { type: String, required: true },
  hint: { type: String, default: '' },
  tone: { type: String, default: 'info' },
  to: { type: Object, default: null },
})
</script>
