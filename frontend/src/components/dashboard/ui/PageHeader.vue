<template>
  <header class="dash-page-header">
    <RouterLink v-if="back" :to="back.to" class="dash-back">
      <DashIcon name="back" :size="16" /> {{ back.label }}
    </RouterLink>
    <div class="flex flex-wrap items-start justify-between gap-4">
      <div class="min-w-0">
        <h1 class="font-display text-2xl sm:text-[1.75rem] font-bold text-ink tracking-tight break-words">{{ title }}</h1>
        <p v-if="subtitle || $slots.subtitle" class="mt-1 text-sm text-ink-2"><slot name="subtitle">{{ subtitle }}</slot></p>
      </div>
      <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2 shrink-0"><slot name="actions" /></div>
    </div>
  </header>
</template>

<script setup>
import DashIcon from './DashIcon.vue'

defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
  // { to: RouteLocation, label: string }
  back: { type: Object, default: null },
})
</script>
