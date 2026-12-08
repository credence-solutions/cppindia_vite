<template>
  <div>
    <PageHero
      overline="Register"
      :title="info?.title || 'Event registration'"
      subtitle="Free to attend. We'll email you a link to confirm your spot."
      :breadcrumb="[{ label: 'Events', path: '/events' }, { label: 'Register' }]"
    />

    <section class="section--sm">
      <div class="container max-w-2xl">
        <p v-if="loading" class="text-sm text-ink-3" role="status">Loading…</p>

        <div v-else-if="unavailableMsg" class="p-5 bg-surface border border-wire-light rounded-xl text-sm text-ink-2">
          <p>{{ unavailableMsg }}</p>
          <a
            v-if="fallbackUrl"
            :href="fallbackUrl"
            target="_blank"
            rel="noopener noreferrer"
            class="btn btn--primary mt-4 inline-flex"
          >Register on the event page</a>
        </div>

        <div v-else-if="info && info.status !== 'open'" class="p-5 bg-surface border border-wire-light rounded-xl text-sm text-ink-2" role="status">
          {{ closedCopy[info.status] }}
        </div>

        <div v-else-if="done" class="p-5 rounded-xl text-sm font-medium bg-[rgba(46,125,50,0.1)] border border-[rgba(46,125,50,0.3)] text-green-600" role="status">
          Check your inbox to confirm your registration.
        </div>

        <div v-else-if="info" class="bg-surface border border-wire-light rounded-2xl p-5 sm:p-8">
          <p class="text-sm text-ink-2 mb-6">
            <span v-if="info.starts_at">{{ formatIst(info.starts_at) }}</span>
            <span v-if="info.location_text"> · {{ info.location_text }}</span>
          </p>

          <form class="flex flex-col gap-4" novalidate @submit.prevent="submit(form)">
            <div class="flex flex-col gap-2">
              <label for="r-name" class="text-sm font-medium text-ink">Your Name *</label>
              <input id="r-name" v-model="form.name" type="text" required autocomplete="name"
                :aria-invalid="!!fieldErrors.name" :aria-describedby="fieldErrors.name ? 'r-name-err' : undefined"
                :class="inputClass" />
              <p v-if="fieldErrors.name" id="r-name-err" class="text-xs text-red-500" role="alert">{{ fieldErrors.name }}</p>
            </div>

            <div class="flex flex-col gap-2">
              <label for="r-email" class="text-sm font-medium text-ink">Email Address *</label>
              <input id="r-email" v-model="form.email" type="email" required autocomplete="email" placeholder="you@example.com"
                :aria-invalid="!!fieldErrors.email" :aria-describedby="fieldErrors.email ? 'r-email-err' : undefined"
                :class="inputClass" />
              <p v-if="fieldErrors.email" id="r-email-err" class="text-xs text-red-500" role="alert">{{ fieldErrors.email }}</p>
            </div>

            <div class="flex flex-col gap-2">
              <label for="r-org" class="text-sm font-medium text-ink">Organisation</label>
              <input id="r-org" v-model="form.organisation" type="text" autocomplete="organization"
                :aria-invalid="!!fieldErrors.organisation" :aria-describedby="fieldErrors.organisation ? 'r-org-err' : undefined"
                :class="inputClass" />
              <p v-if="fieldErrors.organisation" id="r-org-err" class="text-xs text-red-500" role="alert">{{ fieldErrors.organisation }}</p>
            </div>

            <div class="flex flex-col gap-2">
              <label for="r-exp" class="text-sm font-medium text-ink">C++ experience</label>
              <select id="r-exp" v-model="form.experience_level" :class="inputClass">
                <option value="">Prefer not to say</option>
                <option value="student">Student</option>
                <option value="beginner">Beginner</option>
                <option value="intermediate">Intermediate</option>
                <option value="advanced">Advanced</option>
              </select>
              <p v-if="fieldErrors.experience_level" class="text-xs text-red-500" role="alert">{{ fieldErrors.experience_level }}</p>
            </div>

            <div class="flex flex-col gap-2">
              <label for="r-heard" class="text-sm font-medium text-ink">How did you hear about us?</label>
              <input id="r-heard" v-model="form.heard_from" type="text"
                :aria-invalid="!!fieldErrors.heard_from" :aria-describedby="fieldErrors.heard_from ? 'r-heard-err' : undefined"
                :class="inputClass" />
              <p v-if="fieldErrors.heard_from" id="r-heard-err" class="text-xs text-red-500" role="alert">{{ fieldErrors.heard_from }}</p>
            </div>

            <!-- Honeypot: real users never see or fill this. -->
            <div class="absolute -left-[9999px] w-px h-px overflow-hidden" aria-hidden="true">
              <label for="r-website">Website</label>
              <input id="r-website" v-model="form.website" type="text" name="website" tabindex="-1" autocomplete="off" />
            </div>

            <div class="flex flex-col gap-3">
              <label class="flex items-start gap-2 text-sm text-ink-2">
                <input v-model="form.coc_accepted" type="checkbox" class="mt-1"
                  :aria-invalid="!!fieldErrors.coc_accepted" :aria-describedby="fieldErrors.coc_accepted ? 'r-coc-err' : undefined" />
                <span>I agree to follow the <RouterLink to="/code-of-conduct" class="text-secondary underline" target="_blank">Code of Conduct</RouterLink>. *</span>
              </label>
              <p v-if="fieldErrors.coc_accepted" id="r-coc-err" class="text-xs text-red-500" role="alert">{{ fieldErrors.coc_accepted }}</p>
              <label class="flex items-start gap-2 text-sm text-ink-2">
                <input v-model="form.recording_consent" type="checkbox" class="mt-1" />
                <span>I'm OK with this session being recorded and shared.</span>
              </label>
              <label class="flex items-start gap-2 text-sm text-ink-2">
                <input v-model="form.announcements_opt_in" type="checkbox" class="mt-1" />
                <span>Email me about future CppIndia events</span>
              </label>
            </div>

            <div class="flex flex-col gap-2">
              <button type="submit" class="btn btn--primary w-full justify-center" :disabled="sending">
                {{ sending ? 'Sending…' : 'Register' }}
              </button>
              <p v-if="formError" class="text-sm text-red-500" role="alert">{{ formError }}</p>
            </div>
          </form>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useHead } from '@/composables/useHead'
import { useFormSubmit } from '@/composables/useFormSubmit'
import PageHero from '@/components/common/PageHero.vue'
import { getRegistrationStatus, submitRegistration } from '@/services/api/public'
import { validateRegistration } from '@/utils/formRules'
import { formatIst } from '@/utils/ist'
import { SITE } from '@/constants'
import eventsData from '@/data/events.json'

const route = useRoute()
const eventId = route.params.id

useHead({ title: 'Register | CppIndia', robots: 'noindex' })

const inputClass =
  'px-4 py-3 border border-wire rounded-md font-sans text-sm text-ink bg-canvas placeholder:text-ink-3 focus:outline-none focus:border-secondary focus:ring-2 focus:ring-primary/10 transition-colors'

const closedCopy = {
  closed: 'Registration has closed.',
  full: 'Sorry, this event is full.',
  not_started: "Registration hasn't opened yet. Please check back soon.",
}

const loading = ref(true)
const info = ref(null)
const unavailableMsg = ref('')
const fallbackUrl = eventsData.find((e) => e.id === eventId)?.registrationUrl || ''

const form = reactive({
  name: '', email: '', organisation: '', experience_level: '', heard_from: '',
  coc_accepted: false, recording_consent: false, announcements_opt_in: false, website: '',
})

const { sending, done, formError, fieldErrors, submit } = useFormSubmit({
  validate: validateRegistration,
  unavailable: `Online registration is temporarily unavailable. Email ${SITE.email}`,
  send: (f, startedAt) => {
    const payload = {
      name: f.name.trim(), email: f.email.trim(),
      coc_accepted: f.coc_accepted, recording_consent: f.recording_consent,
      announcements_opt_in: f.announcements_opt_in,
      website: f.website, form_started_at: startedAt,
    }
    if (f.organisation.trim()) payload.organisation = f.organisation.trim()
    if (f.experience_level) payload.experience_level = f.experience_level
    if (f.heard_from.trim()) payload.heard_from = f.heard_from.trim()
    return submitRegistration(eventId, payload)
  },
})

onMounted(async () => {
  try {
    info.value = await getRegistrationStatus(eventId)
  } catch {
    unavailableMsg.value = fallbackUrl
      ? 'Online registration is unavailable right now.'
      : `Registration isn't available online. Email ${SITE.email}`
  } finally {
    loading.value = false
  }
})
</script>
