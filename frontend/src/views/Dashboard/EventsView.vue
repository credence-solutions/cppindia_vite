<template>
  <div class="dash-page">
    <PageHeader title="Events"
      subtitle="Every event on the website, from events.json. Open one to set up or manage online registration." />

    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>

    <UiPanel v-if="!loading" :title="`Upcoming (${upcoming.length})`" flush>
      <EmptyState v-if="!upcoming.length" title="No upcoming events"
        text="Add the next event to frontend/src/data/events.json and it will appear here." icon="events" />
      <EventRow v-for="e in upcoming" :key="e.id" :event="e" />
    </UiPanel>

    <UiPanel v-if="!loading && past.length" :title="`Past (${past.length})`" flush>
      <EventRow v-for="e in past" :key="e.id" :event="e" />
    </UiPanel>

    <p v-if="loading" class="text-sm text-ink-2" role="status">Loading…</p>

    <UiPanel v-if="orphans.length" title="Not on the website"
      subtitle="Registration settings saved for an id that is not in events.json. Add the event to events.json, or ignore these." flush>
      <RouterLink v-for="o in orphans" :key="o.id" :to="{ name: 'DashboardEventDetail', params: { id: o.id } }"
        class="dash-row hover:bg-canvas">
        <div class="min-w-0">
          <p class="text-sm font-semibold text-ink">{{ o.title }}</p>
          <p class="font-mono text-xs text-ink-3 mt-0.5">{{ o.id }}</p>
        </div>
        <StatusBadge status="missing" label="Not in events.json" tone="warning" />
      </RouterLink>
    </UiPanel>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useHead } from '@/composables/useHead'
import { listEvents } from '@/services/api/dashboard'
import { mergeEventLists, eventDateIso } from '@/utils/eventCatalog'
import eventsData from '@/data/events.json'
import EventRow from '@/components/dashboard/EventRow.vue'
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import EmptyState from '@/components/dashboard/ui/EmptyState.vue'
import { errorText } from './authUi'

useHead({ title: 'Events | CppIndia', robots: 'noindex' })

const merged = ref({ events: [], orphans: [] })
const loading = ref(true)
const error = ref('')

const byDate = (a, b) => eventDateIso(a).localeCompare(eventDateIso(b))
const upcoming = computed(() => merged.value.events.filter((e) => !e.isPast).sort(byDate))
const past = computed(() => merged.value.events.filter((e) => e.isPast).sort((a, b) => byDate(b, a)))
const orphans = computed(() => merged.value.orphans)

onMounted(async () => {
  try {
    merged.value = mergeEventLists(eventsData, await listEvents())
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
})
</script>
