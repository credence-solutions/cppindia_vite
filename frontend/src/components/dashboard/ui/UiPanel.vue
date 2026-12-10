<template>
  <section class="dash-panel">
    <div v-if="title || $slots.actions" class="dash-panel__head">
      <div class="min-w-0">
        <h2 class="dash-panel__title">{{ title }}</h2>
        <p v-if="subtitle" class="dash-panel__subtitle">{{ subtitle }}</p>
      </div>
      <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2"><slot name="actions" /></div>
    </div>
    <div :class="flush ? '' : 'dash-panel__body'"><slot /></div>
  </section>
</template>

<script setup>
defineProps({
  title: { type: String, default: '' },
  subtitle: { type: String, default: '' },
  // No inner padding (for tables and lists that run edge to edge).
  flush: Boolean,
})
</script>
