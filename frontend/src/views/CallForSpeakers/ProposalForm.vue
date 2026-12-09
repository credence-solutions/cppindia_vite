<!-- Proposal form backed by the API (only mounted when FORMS_BACKEND is on). -->
<template>
  <div>
    <p v-if="loading" class="text-sm text-ink-3" role="status">Loading…</p>

    <p v-else-if="unavailable" class="text-sm text-ink-2" role="alert">{{ unavailable }}</p>

    <p v-else-if="!cfps.length" class="text-sm text-ink-2" role="status">
      There's no open call for speakers right now. Check back soon, or email
      <a :href="`mailto:${SITE.email}`" class="text-secondary underline">{{ SITE.email }}</a>.
    </p>

    <p v-else-if="done" class="p-4 rounded-md text-sm font-medium bg-[rgba(46,125,50,0.1)] border border-[rgba(46,125,50,0.3)] text-green-600" role="status">
      Check your inbox to confirm your proposal.
    </p>

    <form v-else class="flex flex-col gap-4" novalidate @submit.prevent="submit(form)">
      <div v-if="cfps.length > 1" class="flex flex-col gap-2">
        <label for="p-cfp" class="text-sm font-medium text-ink">Call</label>
        <select id="p-cfp" v-model="slug" :class="inputClass">
          <option v-for="c in cfps" :key="c.slug" :value="c.slug">{{ c.title }}</option>
        </select>
      </div>
      <p v-else-if="cfps[0]?.closes_at" class="text-xs text-ink-3">
        {{ cfps[0].title }} closes {{ formatIst(cfps[0].closes_at) }}.
      </p>

      <div v-for="f in textFields" :key="f.key" class="flex flex-col gap-2">
        <label :for="`p-${f.key}`" class="text-sm font-medium text-ink">{{ f.label }}{{ f.required ? ' *' : '' }}</label>
        <textarea
          v-if="f.rows"
          :id="`p-${f.key}`" v-model="form[f.key]" :rows="f.rows" :required="f.required"
          :aria-invalid="!!fieldErrors[f.key]" :aria-describedby="describe(f.key)"
          :class="[inputClass, 'resize-y']"
        />
        <input
          v-else
          :id="`p-${f.key}`" v-model="form[f.key]" :type="f.type || 'text'" :required="f.required"
          :autocomplete="f.autocomplete" :placeholder="f.placeholder"
          :aria-invalid="!!fieldErrors[f.key]" :aria-describedby="describe(f.key)"
          :class="inputClass"
        />
        <p v-if="f.limit" :id="`p-${f.key}-hint`" class="text-xs text-ink-3">{{ charCount(form[f.key]) }} / {{ f.limit }}</p>
        <p v-if="fieldErrors[f.key]" :id="`p-${f.key}-err`" class="text-xs text-red-500" role="alert">{{ fieldErrors[f.key] }}</p>
      </div>

      <div class="grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div class="flex flex-col gap-2">
          <label for="p-format" class="text-sm font-medium text-ink">Format *</label>
          <select id="p-format" v-model="form.format" required :aria-invalid="!!fieldErrors.format" :class="inputClass">
            <option value="talk_60">Talk (60 min)</option>
            <option value="talk_30">Talk (30 min)</option>
            <option value="lightning">Lightning talk</option>
            <option value="workshop">Workshop</option>
          </select>
          <p v-if="fieldErrors.format" class="text-xs text-red-500" role="alert">{{ fieldErrors.format }}</p>
        </div>
        <div class="flex flex-col gap-2">
          <label for="p-level" class="text-sm font-medium text-ink">Audience level *</label>
          <select id="p-level" v-model="form.level" required :aria-invalid="!!fieldErrors.level" :class="inputClass">
            <option value="beginner">Beginner</option>
            <option value="intermediate">Intermediate</option>
            <option value="advanced">Advanced</option>
          </select>
          <p v-if="fieldErrors.level" class="text-xs text-red-500" role="alert">{{ fieldErrors.level }}</p>
        </div>
      </div>

      <fieldset class="flex flex-col gap-2">
        <legend class="text-sm font-medium text-ink mb-1">Topics (up to {{ LIMITS.topics }})</legend>
        <div class="flex flex-wrap gap-2">
          <label v-for="t in TOPICS" :key="t" class="inline-flex items-center gap-1.5 text-xs text-ink-2">
            <input v-model="form.topics" type="checkbox" :value="t" />
            {{ t }}
          </label>
        </div>
        <p v-if="fieldErrors.topics" class="text-xs text-red-500" role="alert">{{ fieldErrors.topics }}</p>
      </fieldset>

      <!-- Honeypot: real users never see or fill this. -->
      <div class="absolute -left-[9999px] w-px h-px overflow-hidden" aria-hidden="true">
        <label for="p-website">Website</label>
        <input id="p-website" v-model="form.website" type="text" name="website" tabindex="-1" autocomplete="off" />
      </div>

      <div class="flex flex-col gap-3">
        <label class="flex items-start gap-2 text-sm text-ink-2">
          <input v-model="form.coc_accepted" type="checkbox" class="mt-1"
            :aria-invalid="!!fieldErrors.coc_accepted" :aria-describedby="fieldErrors.coc_accepted ? 'p-coc-err' : undefined" />
          <span>I agree to follow the <RouterLink to="/code-of-conduct" class="text-secondary underline" target="_blank">Code of Conduct</RouterLink>. *</span>
        </label>
        <p v-if="fieldErrors.coc_accepted" id="p-coc-err" class="text-xs text-red-500" role="alert">{{ fieldErrors.coc_accepted }}</p>
        <label class="flex items-start gap-2 text-sm text-ink-2">
          <input v-model="form.recording_consent" type="checkbox" class="mt-1" />
          <span>I'm OK with my talk being recorded and shared.</span>
        </label>
        <label class="flex items-start gap-2 text-sm text-ink-2">
          <input v-model="form.announcements_opt_in" type="checkbox" class="mt-1" />
          <span>Email me about future CppIndia events</span>
        </label>
      </div>

      <div class="flex flex-col gap-2">
        <button type="submit" class="btn btn--primary w-full justify-center" :disabled="sending">
          {{ sending ? 'Sending…' : 'Submit Proposal' }}
        </button>
        <p v-if="formError" class="text-sm text-red-500" role="alert">{{ formError }}</p>
      </div>
    </form>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useFormSubmit } from '@/composables/useFormSubmit'
import { ApiError } from '@/services/api'
import { getOpenCfps, submitProposal } from '@/services/api/public'
import { LIMITS, TOPICS, charCount, validateProposal } from '@/utils/formRules'
import { formatIst } from '@/utils/ist'
import { SITE } from '@/constants'

const inputClass =
  'px-4 py-3 border border-wire rounded-md font-sans text-sm text-ink bg-canvas placeholder:text-ink-3 focus:outline-none focus:border-secondary focus:ring-2 focus:ring-primary/10 transition-colors'

const textFields = [
  { key: 'name', label: 'Your Name', required: true, autocomplete: 'name', limit: LIMITS.name },
  { key: 'email', label: 'Email Address', required: true, type: 'email', autocomplete: 'email', placeholder: 'you@example.com' },
  { key: 'title', label: 'Talk Title', required: true, limit: LIMITS.title },
  { key: 'abstract', label: 'Abstract', required: true, rows: 6, limit: LIMITS.abstract },
  { key: 'bio', label: 'Short Bio', required: true, rows: 3, limit: LIMITS.bio },
  { key: 'co_speakers', label: 'Co-speakers', limit: LIMITS.co_speakers },
  { key: 'previous_talks_url', label: 'Link to a previous talk', type: 'url', limit: LIMITS.previous_talks_url },
]

const limitKeys = new Set(textFields.filter((f) => f.limit).map((f) => f.key))
const describe = (key) =>
  [limitKeys.has(key) && `p-${key}-hint`, fieldErrors[key] && `p-${key}-err`].filter(Boolean).join(' ') || undefined

const loading = ref(true)
const unavailable = ref('')
const cfps = ref([])
const slug = ref('')

const form = reactive({
  name: '', email: '', title: '', abstract: '', format: 'talk_60', level: 'intermediate',
  bio: '', co_speakers: '', previous_talks_url: '', topics: [],
  coc_accepted: false, recording_consent: false, announcements_opt_in: false, website: '',
})

const { sending, done, formError, fieldErrors, submit } = useFormSubmit({
  validate: validateProposal,
  unavailable: `Online submission is temporarily unavailable. Email ${SITE.email}`,
  send: (f, elapsedMs) => {
    const payload = {
      name: f.name.trim(), email: f.email.trim(), title: f.title.trim(),
      abstract: f.abstract.trim(), format: f.format, level: f.level, bio: f.bio.trim(),
      topics: f.topics, coc_accepted: f.coc_accepted,
      recording_consent: f.recording_consent, announcements_opt_in: f.announcements_opt_in,
      website: f.website, form_elapsed_ms: elapsedMs,
    }
    if (f.co_speakers.trim()) payload.co_speakers = f.co_speakers.trim()
    if (f.previous_talks_url.trim()) payload.previous_talks_url = f.previous_talks_url.trim()
    return submitProposal(slug.value, payload)
  },
})

onMounted(async () => {
  try {
    cfps.value = (await getOpenCfps()) || []
    slug.value = cfps.value[0]?.slug || ''
  } catch (e) {
    unavailable.value = e instanceof ApiError && e.code !== 'NETWORK_ERROR'
      ? `Online submission isn't available right now. Email ${SITE.email}`
      : `Online submission is temporarily unavailable. Email ${SITE.email}`
  } finally {
    loading.value = false
  }
})
</script>
