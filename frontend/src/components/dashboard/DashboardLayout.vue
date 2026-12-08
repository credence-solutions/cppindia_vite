<template>
  <div class="min-h-screen bg-canvas text-ink">
    <div v-if="showShell" class="flex flex-col md:flex-row min-h-screen">
      <aside class="md:w-64 shrink-0 bg-surface border-b md:border-b-0 md:border-r border-wire-light p-4 flex flex-col gap-4">
        <RouterLink :to="{ name: 'DashboardHome' }" class="font-semibold text-ink">CppIndia staff</RouterLink>
        <nav aria-label="Dashboard" class="flex flex-row md:flex-col flex-wrap gap-1">
          <RouterLink
            v-for="item in visibleItems"
            :key="item.route"
            :to="{ name: item.route }"
            class="px-3 py-2 rounded-md text-sm text-ink-2 hover:bg-canvas"
            active-class="bg-canvas font-medium text-ink"
          >{{ item.label }}</RouterLink>
        </nav>
        <div class="md:mt-auto flex flex-col gap-2 text-sm">
          <p class="text-ink-2">
            <span class="font-medium text-ink">{{ auth.user?.name }}</span><br />
            <span>{{ auth.user?.role }}</span>
          </p>
          <button type="button" class="btn btn--outline justify-center" :disabled="leaving" @click="logout">
            {{ leaving ? 'Signing out…' : 'Log out' }}
          </button>
        </div>
      </aside>
      <main class="flex-1 p-4 sm:p-8 min-w-0">
        <RouterView />
      </main>
    </div>
    <main v-else class="px-4 py-10 sm:py-16">
      <RouterView />
    </main>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'

useHead({ title: 'Dashboard | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const leaving = ref(false)

// Pages land in later tasks; an item only shows once its route is registered.
const NAV_ITEMS = [
  { label: 'Proposals', route: 'DashboardProposals', permission: 'proposal.view' },
  { label: 'CFP calls', route: 'DashboardCfpCalls', permission: 'cfp.manage' },
  { label: 'Events', route: 'DashboardEvents', permission: 'registration.view' },
  { label: 'Announcements', route: 'DashboardAnnouncements', permission: 'announcement.send' },
  { label: 'Staff', route: 'DashboardStaff', permission: 'staff.manage' },
  { label: 'Audit log', route: 'DashboardAuditLog', permission: 'audit.view' },
]

const visibleItems = computed(() =>
  NAV_ITEMS.filter((i) => auth.can(i.permission) && router.hasRoute(i.route)),
)
const showShell = computed(() => auth.isStaff && !route.matched.some((r) => r.meta.public))

async function logout() {
  leaving.value = true
  try {
    await auth.logout()
  } catch {
    // logout() clears the store either way; leave the dashboard regardless
  } finally {
    leaving.value = false
    await router.push({ name: 'DashboardLogin' })
  }
}
</script>
