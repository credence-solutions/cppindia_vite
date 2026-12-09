// Copy for the token action pages (verify / cancel / withdraw / unsubscribe).
// No Vite imports so it loads under `node --test`.

// `full` and `closed` mean the confirmation did NOT happen, so they are failures.
export function verifyOutcome({ kind, result }) {
  const closed = kind === 'proposal' ? 'This call for speakers has closed.' : 'Registration has closed.'
  const copy = {
    confirmed: { text: "You're confirmed. Check your inbox for the details.", isError: false },
    already_confirmed: { text: 'Already confirmed.', isError: false },
    full: { text: 'Sorry, this event is full.', isError: true },
    closed: { text: closed, isError: true },
  }[result]
  return copy || { text: 'Done.', isError: false }
}

// Message for a known API error code, or null to show the API's own message.
export function tokenErrorCopy(action, code) {
  if (code === 'TOKEN_EXPIRED') {
    // Only a verify link is fixed by submitting the form again.
    return action === 'verify' ? 'This link has expired. Please submit the form again.' : 'This link has expired.'
  }
  if (code === 'TOKEN_INVALID') return "This link isn't valid."
  if (code === 'NETWORK_ERROR') return 'Could not reach the server. Please try again.'
  return null
}
