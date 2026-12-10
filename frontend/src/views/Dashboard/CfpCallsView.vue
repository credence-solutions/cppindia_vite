<template>
  <div class="dash-page">
    <PageHeader title="CFP calls" subtitle="Calls for speakers shown on the public Call for Speakers form.">
      <template v-if="!form" #actions>
        <button type="button" class="btn btn--primary dash-btn-sm" @click="startCreate">
          <DashIcon name="plus" :size="16" /> New CFP call
        </button>
      </template>
    </PageHeader>

    <p v-if="error" class="dash-alert dash-tone--danger" role="alert">{{ error }}</p>

    <UiPanel v-if="form" :title="editing ? `Edit ${form.title || form.slug}` : 'New CFP call'"
      subtitle="Times are in IST. Leave “Closes” empty for a rolling call.">
      <form class="grid grid-cols-1 sm:grid-cols-2 gap-4" novalidate @submit.prevent="save">
        <label class="dash-field">Slug
          <input v-model="form.slug" :class="inputClass" :disabled="editing" maxlength="60" required />
          <span v-if="fieldErrors.slug" class="dash-field-error">{{ fieldErrors.slug }}</span>
        </label>
        <label class="dash-field">Title
          <input v-model="form.title" :class="inputClass" maxlength="150" required />
          <span v-if="fieldErrors.title" class="dash-field-error">{{ fieldErrors.title }}</span>
        </label>
        <label class="dash-field">Opens (IST)
          <input v-model="form.opens_at" type="datetime-local" :class="inputClass" />
          <span v-if="fieldErrors.opens_at" class="dash-field-error">{{ fieldErrors.opens_at }}</span>
        </label>
        <label class="dash-field">Closes (IST)
          <input v-model="form.closes_at" type="datetime-local" :class="inputClass" />
          <span v-if="fieldErrors.closes_at" class="dash-field-error">{{ fieldErrors.closes_at }}</span>
        </label>
        <label class="dash-field">Max proposals per email
          <input v-model.number="form.max_per_email" type="number" min="1" :class="inputClass" />
          <span v-if="fieldErrors.max_per_email" class="dash-field-error">{{ fieldErrors.max_per_email }}</span>
        </label>
        <label class="dash-check sm:self-end sm:pb-3">
          <input v-model="form.is_enabled" type="checkbox" /> Enabled (open for submissions)
        </label>
        <p v-if="formError" class="dash-alert dash-tone--danger sm:col-span-2" role="alert">{{ formError }}</p>
        <div class="flex gap-3 sm:col-span-2">
          <button type="submit" class="btn btn--primary dash-btn-sm" :disabled="saving">{{ saving ? 'Saving…' : 'Save' }}</button>
          <button type="button" class="btn btn--outline dash-btn-sm" :disabled="saving" @click="form = null">Cancel</button>
        </div>
      </form>
    </UiPanel>

    <UiPanel flush>
      <p v-if="loading" class="px-5 py-6 text-sm text-ink-2" role="status">Loading…</p>
      <EmptyState v-else-if="!cfps.length" title="No CFP calls yet" text="Create one to start collecting talk proposals." icon="cfp" />
      <div v-for="c in cfps" :key="c.slug" class="dash-row">
        <div class="flex items-start gap-3 min-w-0">
          <span class="dash-stat__icon dash-tone--info"><DashIcon name="cfp" :size="18" /></span>
          <div class="min-w-0">
            <p class="text-sm font-semibold text-ink">{{ c.title }}
              <span class="font-mono text-xs font-normal text-ink-3 ml-1">{{ c.slug }}</span></p>
            <p class="text-xs text-ink-2 mt-1">
              Opens {{ c.opens_at ? formatIst(c.opens_at) : 'immediately' }} ·
              closes {{ c.closes_at ? formatIst(c.closes_at) : 'never (rolling)' }} ·
              up to {{ c.max_per_email }} per speaker
            </p>
          </div>
        </div>
        <div class="flex items-center gap-4">
          <StatusBadge :status="c.is_enabled ? 'enabled' : 'disabled'" />
          <button type="button" class="dash-text-btn" @click="startEdit(c)">Edit</button>
        </div>
      </div>
    </UiPanel>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useHead } from '@/composables/useHead'
import { ApiError } from '@/services/api'
import { listCfps, createCfp, updateCfp } from '@/services/api/dashboard'
import { formatIst, istInputToUtcIso, utcIsoToIstInput } from '@/utils/ist'
import PageHeader from '@/components/dashboard/ui/PageHeader.vue'
import UiPanel from '@/components/dashboard/ui/UiPanel.vue'
import StatusBadge from '@/components/dashboard/ui/StatusBadge.vue'
import EmptyState from '@/components/dashboard/ui/EmptyState.vue'
import DashIcon from '@/components/dashboard/ui/DashIcon.vue'
import { errorText, inputClass } from './authUi'

useHead({ title: 'CFP calls | CppIndia', robots: 'noindex' })

const cfps = ref([])
const loading = ref(true)
const error = ref('')
const form = ref(null)
const editing = ref(false)
const saving = ref(false)
const formError = ref('')
const fieldErrors = reactive({})

const clearErrors = () => {
  formError.value = ''
  for (const k of Object.keys(fieldErrors)) delete fieldErrors[k]
}

async function load() {
  try {
    cfps.value = await listCfps()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}

function startCreate() {
  clearErrors()
  editing.value = false
  form.value = { slug: '', title: '', opens_at: '', closes_at: '', max_per_email: 3, is_enabled: true }
}

function startEdit(c) {
  clearErrors()
  editing.value = true
  form.value = {
    slug: c.slug,
    title: c.title,
    opens_at: c.opens_at ? utcIsoToIstInput(c.opens_at) : '',
    closes_at: c.closes_at ? utcIsoToIstInput(c.closes_at) : '',
    max_per_email: c.max_per_email,
    is_enabled: c.is_enabled,
  }
}

async function save() {
  clearErrors()
  saving.value = true
  const f = form.value
  const data = {
    title: f.title.trim(),
    opens_at: istInputToUtcIso(f.opens_at),
    closes_at: istInputToUtcIso(f.closes_at),
    is_enabled: f.is_enabled,
    max_per_email: f.max_per_email,
  }
  try {
    if (editing.value) await updateCfp(f.slug, data)
    else await createCfp({ slug: f.slug.trim(), ...data })
    form.value = null
    await load()
  } catch (e) {
    if (e instanceof ApiError && e.fields && Object.keys(e.fields).length) {
      for (const [k, v] of Object.entries(e.fields)) fieldErrors[k] = Array.isArray(v) ? v[0] : v
      formError.value = 'Please fix the highlighted fields.'
    } else if (e instanceof ApiError && e.code === 'CFP_EXISTS') {
      fieldErrors.slug = 'A CFP call with this slug already exists.'
    } else {
      formError.value = errorText(e)
    }
  } finally {
    saving.value = false
  }
}

onMounted(load)
</script>
