<template>
  <div class="dash-root min-h-screen">
    <div v-if="showShell" class="flex flex-col md:flex-row min-h-screen">
      <aside class="dash-sidebar md:w-64 shrink-0 md:sticky md:top-0 md:h-screen flex flex-col gap-4 p-3 md:p-4">
        <div class="flex items-center justify-between gap-3">
          <RouterLink :to="{ name: 'DashboardHome' }" class="dash-brand">
            <img :src="assetPath('/assets/images/logo.png')" alt="" />
            <span class="leading-tight">
              <span class="block font-display font-bold text-ink">CppIndia</span>
              <span class="block text-xs text-ink-3">Staff dashboard</span>
            </span>
          </RouterLink>
          <div class="md:hidden">
            <button type="button" class="dash-text-btn" :disabled="leaving" @click="logout">
              <DashIcon name="logout" :size="16" /> {{ leaving ? 'Signing out…' : 'Log out' }}
            </button>
          </div>
        </div>

        <nav aria-label="Dashboard" class="flex md:flex-col gap-1 overflow-x-auto md:overflow-visible -mx-1 px-1 md:mx-0 md:px-0 md:mt-2">
          <p class="dash-nav-section hidden md:block mb-1">Menu</p>
          <RouterLink
            v-for="item in visibleItems"
            :key="item.route"
            :to="{ name: item.route }"
            class="dash-nav-link"
            :class="{ 'is-active': isActive(item) }"
            :aria-current="isActive(item) ? 'page' : undefined"
          >
            <DashIcon :name="item.icon" />
            <span>{{ item.label }}</span>
          </RouterLink>
        </nav>

        <div class="hidden md:flex md:mt-auto flex-col gap-3 pt-4 border-t border-wire-light">
          <div class="flex items-center gap-3 px-1 min-w-0">
            <span class="dash-avatar">{{ initials }}</span>
            <div class="min-w-0">
              <p class="text-sm font-semibold text-ink truncate">{{ auth.user?.name }}</p>
              <p class="text-xs text-ink-3 truncate">{{ auth.user?.email }}</p>
            </div>
          </div>
          <div class="flex items-center justify-between px-1">
            <StatusBadge :status="auth.user?.role" :tone="auth.user?.role === 'admin' ? 'info' : 'neutral'" />
            <button type="button" class="dash-text-btn" :disabled="leaving" @click="logout">
              <DashIcon name="logout" :size="16" /> {{ leaving ? 'Signing out…' : 'Log out' }}
            </button>
          </div>
        </div>
      </aside>

      <main class="flex-1 min-w-0 px-4 py-6 sm:px-8 sm:py-8">
        <div class="max-w-6xl mx-auto">
          <RouterView />
        </div>
      </main>
    </div>
    <main v-else class="dash-auth">
      <RouterView />
    </main>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { useHead } from '@/composables/useHead'
import { useAssetPath } from '@/composables/useAssetPath'
import DashIcon from './ui/DashIcon.vue'
import StatusBadge from './ui/StatusBadge.vue'
import '@/styles/dashboard.scss'

useHead({ title: 'Dashboard | CppIndia', robots: 'noindex' })

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const { assetPath } = useAssetPath()
const leaving = ref(false)

// An item only shows when the user has its permission and its route is registered.
// `match` lists the route names that keep the item highlighted (detail pages).
const NAV_ITEMS = [
  { label: 'Overview', route: 'DashboardHome', icon: 'overview', match: ['DashboardHome'] },
  { label: 'Proposals', route: 'DashboardProposals', icon: 'proposals', permission: 'proposal.view',
    match: ['DashboardProposals', 'DashboardProposalDetail'] },
  { label: 'CFP calls', route: 'DashboardCfpCalls', icon: 'cfp', permission: 'cfp.manage', match: ['DashboardCfpCalls'] },
  { label: 'Events', route: 'DashboardEvents', icon: 'events', permission: 'registration.view',
    match: ['DashboardEvents', 'DashboardEventDetail'] },
  { label: 'Announcements', route: 'DashboardAnnouncements', icon: 'announcements', permission: 'announcement.send',
    match: ['DashboardAnnouncements'] },
  { label: 'Staff', route: 'DashboardStaff', icon: 'staff', permission: 'staff.manage', match: ['DashboardStaff'] },
  { label: 'Audit log', route: 'DashboardAuditLog', icon: 'audit', permission: 'audit.view', match: ['DashboardAuditLog'] },
]

const visibleItems = computed(() =>
  NAV_ITEMS.filter((i) => (!i.permission || auth.can(i.permission)) && router.hasRoute(i.route)),
)
const isActive = (item) => item.match.includes(route.name)
const showShell = computed(() => auth.isStaff && !route.matched.some((r) => r.meta.public))

const initials = computed(() =>
  (auth.user?.name || '?')
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0].toUpperCase())
    .join(''),
)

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
