<template>
  <div class="flex flex-col items-center justify-center text-center gap-2 py-10 px-4">
    <span class="dash-stat__icon dash-tone--neutral"><DashIcon :name="icon" :size="20" /></span>
    <p class="text-sm font-medium text-ink">{{ title }}</p>
    <p v-if="text" class="text-sm text-ink-2 max-w-sm">{{ text }}</p>
    <slot />
  </div>
</template>

<script setup>
import DashIcon from './DashIcon.vue'

defineProps({
  title: { type: String, required: true },
  text: { type: String, default: '' },
  icon: { type: String, default: 'inbox' },
})
</script>
