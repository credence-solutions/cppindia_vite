<template>
  <div class="max-w-4xl">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-semibold">CFP calls</h1>
      <button v-if="!form" type="button" class="btn btn--primary" @click="startCreate">New CFP call</button>
    </div>

    <p v-if="error" class="text-sm text-red-500 mt-4" role="alert">{{ error }}</p>
    <p v-if="loading" class="text-sm text-ink-2 mt-4" role="status">Loading…</p>

    <form v-if="form" :class="[cardClass, 'mt-6']" novalidate @submit.prevent="save">
      <h2 class="text-lg font-semibold">{{ editing ? `Edit ${form.slug}` : 'New CFP call' }}</h2>
      <label class="flex flex-col gap-1 text-sm">Slug
        <input v-model="form.slug" :class="inputClass" :disabled="editing" maxlength="64" required />
        <span v-if="fieldErrors.slug" class="text-red-500">{{ fieldErrors.slug }}</span>
      </label>
      <label class="flex flex-col gap-1 text-sm">Title
        <input v-model="form.title" :class="inputClass" maxlength="200" required />
        <span v-if="fieldErrors.title" class="text-red-500">{{ fieldErrors.title }}</span>
      </label>
      <label class="flex flex-col gap-1 text-sm">Opens (IST)
        <input v-model="form.opens_at" type="datetime-local" :class="inputClass" />
        <span v-if="fieldErrors.opens_at" class="text-red-500">{{ fieldErrors.opens_at }}</span>
      </label>
      <label class="flex flex-col gap-1 text-sm">Closes (IST)
        <input v-model="form.closes_at" type="datetime-local" :class="inputClass" />
        <span v-if="fieldErrors.closes_at" class="text-red-500">{{ fieldErrors.closes_at }}</span>
      </label>
      <label class="flex flex-col gap-1 text-sm">Max proposals per email
        <input v-model.number="form.max_per_email" type="number" min="1" :class="inputClass" />
        <span v-if="fieldErrors.max_per_email" class="text-red-500">{{ fieldErrors.max_per_email }}</span>
      </label>
      <label class="flex items-center gap-2 text-sm">
        <input v-model="form.is_enabled" type="checkbox" /> Enabled
      </label>
      <p v-if="formError" class="text-sm text-red-500" role="alert">{{ formError }}</p>
      <div class="flex gap-3">
        <button type="submit" class="btn btn--primary" :disabled="saving">{{ saving ? 'Saving…' : 'Save' }}</button>
        <button type="button" class="btn btn--outline" :disabled="saving" @click="form = null">Cancel</button>
      </div>
    </form>

    <ul class="flex flex-col gap-3 mt-6">
      <li v-for="c in cfps" :key="c.slug"
        class="bg-surface border border-wire-light rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div class="text-sm min-w-0">
          <p class="font-medium text-ink">{{ c.title }} <span class="text-ink-2 font-normal">({{ c.slug }})</span></p>
          <p class="text-ink-2">
            {{ c.is_enabled ? 'Enabled' : 'Disabled' }} ·
            opens {{ c.opens_at ? formatIst(c.opens_at) : 'immediately' }} ·
            closes {{ c.closes_at ? formatIst(c.closes_at) : 'never' }} ·
            max {{ c.max_per_email }} per email
          </p>
        </div>
        <button type="button" class="btn btn--outline" @click="startEdit(c)">Edit</button>
      </li>
    </ul>
    <p v-if="!loading && !cfps.length" class="text-sm text-ink-2 mt-4">No CFP calls yet.</p>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useHead } from '@/composables/useHead'
import { ApiError } from '@/services/api'
import { listCfps, createCfp, updateCfp } from '@/services/api/dashboard'
import { formatIst, istInputToUtcIso, utcIsoToIstInput } from '@/utils/ist'
import { cleanMessage } from '@/utils/formRules'
import { cardClass, errorText, inputClass } from './authUi'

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
      for (const [k, v] of Object.entries(e.fields)) fieldErrors[k] = cleanMessage(Array.isArray(v) ? v[0] : v)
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
