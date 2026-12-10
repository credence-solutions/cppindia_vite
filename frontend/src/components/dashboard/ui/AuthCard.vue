<template>
  <div class="dash-auth-card">
    <div class="flex flex-col items-center text-center gap-3">
      <img :src="assetPath('/assets/images/logo.png')" alt="CppIndia" class="w-14 h-14 rounded-2xl" />
      <div>
        <h1 class="font-display text-2xl font-bold text-ink tracking-tight">{{ title }}</h1>
        <p v-if="subtitle" class="mt-1 text-sm text-ink-2">{{ subtitle }}</p>
      </div>
    </div>
    <slot />
  </div>
  <p class="mt-6 text-center text-xs text-ink-3">CppIndia staff dashboard · for organisers and moderators</p>
</template>

<script setup>
import { useAssetPath } from '@/composables/useAssetPath'

defineProps({
  title: { type: String, required: true },
  subtitle: { type: String, default: '' },
})

const { assetPath } = useAssetPath()
</script>
