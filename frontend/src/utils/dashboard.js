import { istInputToUtcIso, utcIsoToIstInput } from './ist.js'

// Pure dashboard helpers (no Vite imports, so they load under node --test).

// What "Send decision emails" will do for the current selection: accepted and
// rejected get an email; anything else (maybe, submitted, withdrawn) or already
// emailed is skipped.
export function summariseNotify(proposals, selectedIds) {
  const selected = new Set(selectedIds)
  const out = { accepted: 0, rejected: 0, skipped: 0 }
  for (const p of proposals) {
    if (!selected.has(p.id)) continue
    if (p.decision_notified_at) out.skipped++ // already emailed; the API skips it too
    else if (p.status === 'accepted') out.accepted++
    else if (p.status === 'rejected') out.rejected++
    else out.skipped++
  }
  return out
}

// After saving an event: offer to email registrants only if the time moved and
// somebody is confirmed.
export const needsChangePrompt = (result) =>
  !!result && result.time_changed === true && (result.confirmed_count ?? 0) > 0

export function recipientsText(count, noun = 'confirmed registrant') {
  if (count === 0) return noun === 'confirmed registrant' ? 'There are no confirmed registrants to email.' : `There are no ${noun}s to email.`
  return `This will email ${count} ${noun}${count === 1 ? '' : 's'}.`
}

export const isSendConfirmed = (typed) => String(typed ?? '').trim() === 'SEND'

export const blankEventForm = () => ({
  title: '', starts_at: '', ends_at: '', registration_opens_at: '', registration_closes_at: '',
  registration_enabled: true, capacity: '', join_url: '', location_text: 'Online',
})

const toInput = (iso) => (iso ? utcIsoToIstInput(iso) : '')

export const eventToForm = (e) => ({
  title: e.title,
  starts_at: toInput(e.starts_at),
  ends_at: toInput(e.ends_at),
  registration_opens_at: toInput(e.registration_opens_at),
  registration_closes_at: toInput(e.registration_closes_at),
  registration_enabled: !!e.registration_enabled,
  capacity: e.capacity ?? '',
  join_url: e.join_url ?? '',
  location_text: e.location_text ?? '',
})

export function eventFormToPayload(f) {
  const cap = String(f.capacity ?? '').trim()
  return {
    title: f.title.trim(),
    starts_at: istInputToUtcIso(f.starts_at),
    ends_at: istInputToUtcIso(f.ends_at),
    registration_opens_at: istInputToUtcIso(f.registration_opens_at),
    registration_closes_at: istInputToUtcIso(f.registration_closes_at),
    registration_enabled: !!f.registration_enabled,
    capacity: cap ? Number(cap) : null,
    join_url: (f.join_url ?? '').trim() || null,
    location_text: f.location_text.trim(),
  }
}
