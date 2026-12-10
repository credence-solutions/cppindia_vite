<template>
  <RouterLink :to="{ name: 'DashboardEventDetail', params: { id: event.id } }" class="dash-row hover:bg-canvas">
    <div class="flex items-center gap-4 min-w-0">
      <div class="dash-date shrink-0" :class="{ 'opacity-60': event.isPast }">
        <span class="dash-date__month">{{ month(when) }}</span>
        <span class="dash-date__day">{{ day(when) }}</span>
      </div>
      <div class="min-w-0">
        <p class="text-sm font-semibold text-ink">{{ event.title }}</p>
        <p class="text-xs text-ink-2 mt-0.5">{{ subtitle }}</p>
        <p v-if="event.topic" class="text-xs text-ink-3 mt-0.5 truncate">{{ event.topic }}</p>
        <p v-if="counts" class="text-xs text-ink-2 mt-1">
          <span class="font-medium text-ink">{{ counts.confirmed }}</span> confirmed
          <template v-if="event.settings.capacity"> of {{ event.settings.capacity }}</template>
          · {{ counts.pending }} pending · {{ counts.cancelled }} cancelled
        </p>
      </div>
    </div>
    <div class="flex items-center gap-3">
      <StatusBadge v-bind="badge" />
      <DashIcon name="arrow" :size="16" class="text-ink-3" />
    </div>
  </RouterLink>
</template>

<script setup>
import { computed } from 'vue'
import { formatIst, formatIstDate } from '@/utils/ist'
import { jsonEventSchedule, eventDateIso } from '@/utils/eventCatalog'
import StatusBadge from './ui/StatusBadge.vue'
import DashIcon from './ui/DashIcon.vue'

// `event`: an events.json entry merged with `settings` (DB row or null) and `isPast`.
const props = defineProps({ event: { type: Object, required: true } })

const IST = 'Asia/Kolkata'
const month = (iso) => new Intl.DateTimeFormat('en-GB', { month: 'short', timeZone: IST }).format(new Date(iso))
const day = (iso) => new Intl.DateTimeFormat('en-GB', { day: 'numeric', timeZone: IST }).format(new Date(iso))

const when = computed(() => eventDateIso(props.event))
const counts = computed(() => props.event.settings?.counts)
const subtitle = computed(() => {
  const sched = jsonEventSchedule(props.event)
  return [sched ? formatIst(sched.starts_at) : formatIstDate(when.value), props.event.speaker || props.event.type]
    .filter(Boolean)
    .join(' · ')
})

const badge = computed(() => {
  const { settings, isPast } = props.event
  if (!settings) return { status: 'none', label: 'No online registration', tone: 'neutral' }
  if (isPast) return { status: 'closed', label: 'Registration closed', tone: 'neutral' }
  return settings.registration_enabled
    ? { status: 'enabled', label: 'Registration open', tone: 'success' }
    : { status: 'disabled', label: 'Registration off', tone: 'neutral' }
})
</script>
