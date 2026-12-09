import { ref, reactive } from 'vue'
import { ApiError } from '@/services/api'

// Shared submit state for the public forms: validation, API field errors,
// the "sending" lock and the unavailable / too-fast messages.
export function useFormSubmit({ validate, send, unavailable }) {
  const startedAt = Date.now()
  const sending = ref(false)
  const done = ref(false)
  const formError = ref('')
  const fieldErrors = reactive({})

  const setErrors = (errs) => {
    for (const k of Object.keys(fieldErrors)) delete fieldErrors[k]
    Object.assign(fieldErrors, errs)
  }

  async function submit(form) {
    if (sending.value) return
    formError.value = ''
    const errs = validate(form)
    setErrors(errs)
    if (Object.keys(errs).length) {
      formError.value = 'Please fix the highlighted fields.'
      return
    }
    sending.value = true
    try {
      // Elapsed time on the client clock only; the API's time trap never compares clocks.
      await send(form, Date.now() - startedAt)
      done.value = true
    } catch (e) {
      if (!(e instanceof ApiError)) formError.value = 'Something went wrong. Please try again.'
      else if (e.code === 'NETWORK_ERROR') formError.value = unavailable
      else if (e.fields && Object.keys(e.fields).length) {
        setErrors(Object.fromEntries(Object.entries(e.fields).map(([k, v]) => [k, Array.isArray(v) ? v[0] : v])))
        formError.value = 'Please fix the highlighted fields.'
      } else formError.value = e.message
    } finally {
      sending.value = false
    }
  }

  return { sending, done, formError, fieldErrors, submit }
}
