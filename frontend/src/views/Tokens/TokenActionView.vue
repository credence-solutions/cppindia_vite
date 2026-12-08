<template>
  <div>
    <PageHero overline="CppIndia" :title="config.title" :subtitle="config.subtitle" />

    <section class="section--sm">
      <div class="container max-w-xl">
        <div class="bg-surface border border-wire-light rounded-2xl p-5 sm:p-8 flex flex-col gap-4">
          <p v-if="!token" class="text-sm text-ink-2" role="alert">This link isn't valid.</p>

          <template v-else>
            <p v-if="maskedEmail" class="text-sm text-ink-2">
              Email address: <span class="font-medium text-ink">{{ maskedEmail }}</span>
            </p>
            <p v-if="alreadyUnsubscribed && !message" class="text-sm text-ink-2" role="status">
              This address is already unsubscribed from CppIndia announcements.
            </p>

            <p
              v-if="message"
              class="text-sm font-medium"
              :class="isError ? 'text-red-500' : 'text-green-600'"
              :role="isError ? 'alert' : 'status'"
            >{{ message }}</p>

            <button
              v-if="!message && !alreadyUnsubscribed"
              type="button"
              class="btn btn--primary w-full justify-center"
              :disabled="sending || loading"
              @click="run"
            >{{ sending ? 'Working…' : config.button }}</button>
          </template>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { useHead } from '@/composables/useHead'
import PageHero from '@/components/common/PageHero.vue'
import { ApiError } from '@/services/api'
import {
  verifyToken, cancelRegistration, withdrawProposal, getUnsubscribe, unsubscribe,
} from '@/services/api/public'
import { cleanMessage } from '@/utils/formRules'

const props = defineProps({
  action: { type: String, required: true, validator: (v) => ['verify', 'cancel', 'withdraw', 'unsubscribe'].includes(v) },
})

const CONFIG = {
  verify: { title: 'Confirm', subtitle: 'One click to confirm.', button: 'Confirm', head: 'Confirm | CppIndia' },
  cancel: { title: 'Cancel registration', subtitle: 'Cancel your spot at this event.', button: 'Cancel my registration', head: 'Cancel registration | CppIndia' },
  withdraw: { title: 'Withdraw proposal', subtitle: 'Withdraw your talk proposal.', button: 'Withdraw my proposal', head: 'Withdraw proposal | CppIndia' },
  unsubscribe: { title: 'Unsubscribe', subtitle: 'Stop receiving CppIndia announcements.', button: 'Unsubscribe', head: 'Unsubscribe | CppIndia' },
}
const config = computed(() => CONFIG[props.action])

useHead({ title: CONFIG[props.action].head, robots: 'noindex' })

// The token is only ever read from the URL; nothing here navigates based on it.
const token = (useRoute().query.t || '').toString()

const sending = ref(false)
const loading = ref(props.action === 'unsubscribe')
const message = ref('')
const isError = ref(false)
const maskedEmail = ref('')
const alreadyUnsubscribed = ref(false)

onMounted(async () => {
  if (props.action !== 'unsubscribe' || !token) return
  try {
    const r = await getUnsubscribe(token)
    maskedEmail.value = r.masked_email
    alreadyUnsubscribed.value = r.subscribed === false
  } catch (e) {
    fail(e)
  } finally {
    loading.value = false
  }
})

function verifyCopy({ kind, result }) {
  const closed = kind === 'proposal' ? 'This call for speakers has closed.' : 'Registration has closed.'
  return {
    confirmed: "You're confirmed. Check your inbox for the details.",
    already_confirmed: 'Already confirmed.',
    full: 'Sorry, this event is full.',
    closed,
  }[result]
}

function ok(text) {
  isError.value = false
  message.value = text
}

function fail(e) {
  isError.value = true
  if (e instanceof ApiError) {
    if (e.code === 'TOKEN_EXPIRED') message.value = 'This link has expired. Please submit the form again.'
    else if (e.code === 'TOKEN_INVALID') message.value = "This link isn't valid."
    else if (e.code === 'NETWORK_ERROR') message.value = 'Could not reach the server. Please try again.'
    else message.value = cleanMessage(e.message)
  } else message.value = 'Something went wrong. Please try again.'
}

async function run() {
  if (sending.value) return
  sending.value = true
  try {
    if (props.action === 'verify') {
      const r = await verifyToken(token)
      ok(verifyCopy(r) || 'Done.')
    } else if (props.action === 'cancel') {
      const r = await cancelRegistration(token)
      ok(r.result === 'already_cancelled' ? 'This registration was already cancelled.' : 'Your registration has been cancelled.')
    } else if (props.action === 'withdraw') {
      const r = await withdrawProposal(token)
      ok(r.result === 'already_withdrawn' ? 'This proposal was already withdrawn.' : 'Your proposal has been withdrawn.')
    } else {
      await unsubscribe(token)
      ok("You've been unsubscribed from CppIndia announcements.")
    }
  } catch (e) {
    fail(e)
  } finally {
    sending.value = false
  }
}
</script>
