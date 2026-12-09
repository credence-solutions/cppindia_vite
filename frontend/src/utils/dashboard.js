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
