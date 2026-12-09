import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

// Dashboard inputs must not allow more than the API accepts
// (backend src/cfp/router_admin.py: NoteIn.body 2000, CfpCall title 150, SLUG_PATTERN {3,60}).
const read = (f) => readFileSync(new URL(f, import.meta.url), 'utf8')

test('proposal note textarea is capped at the API limit', () => {
  assert.match(read('./ProposalDetailView.vue'), /<textarea id="note-body"[^>]*maxlength="2000"/)
})

test('CFP call slug and title inputs are capped at the API limits', () => {
  const src = read('./CfpCallsView.vue')
  assert.match(src, /v-model="form\.slug"[^>]*maxlength="60"/)
  assert.match(src, /v-model="form\.title"[^>]*maxlength="150"/)
})
