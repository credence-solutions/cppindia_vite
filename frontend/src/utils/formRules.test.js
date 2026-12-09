import { test } from 'node:test'
import assert from 'node:assert/strict'
import { LIMITS, charCount, validateRegistration, validateProposal, TOPICS } from './formRules.js'

const validProposal = () => ({
  name: 'Ada', email: 'ada@example.com', title: 'Concepts', abstract: 'About concepts',
  format: 'talk_60', level: 'intermediate', bio: 'Writes C++', co_speakers: '',
  previous_talks_url: '', topics: [], coc_accepted: true,
})
const validRegistration = () => ({ name: 'Ada', email: 'ada@example.com', coc_accepted: true })

test('limits count code points', () => {
  const base = validProposal()
  assert.equal(charCount('😀'), 1)
  assert.equal(LIMITS.abstract, 2000)
  assert.deepEqual(validateProposal({ ...base, abstract: '😀'.repeat(2000) }), {})
  assert.ok(validateProposal({ ...base, abstract: '😀'.repeat(2001) }).abstract)
})

test('coc must be accepted', () => {
  assert.ok(validateProposal({ ...validProposal(), coc_accepted: false }).coc_accepted)
  assert.ok(validateRegistration({ ...validRegistration(), coc_accepted: false }).coc_accepted)
})

test('more than 5 topics rejected', () => {
  const base = validProposal()
  assert.deepEqual(validateProposal({ ...base, topics: TOPICS.slice(0, 5) }), {})
  assert.ok(validateProposal({ ...base, topics: TOPICS.slice(0, 6) }).topics)
  assert.equal(TOPICS.length, 12)
})

test('non-http previous talks url rejected', () => {
  const base = validProposal()
  assert.ok(validateProposal({ ...base, previous_talks_url: 'ftp://x.example' }).previous_talks_url)
  assert.ok(validateProposal({ ...base, previous_talks_url: 'javascript:alert(1)' }).previous_talks_url)
  assert.deepEqual(validateProposal({ ...base, previous_talks_url: 'https://youtu.be/x' }), {})
})

test('registration requires name and valid email', () => {
  assert.deepEqual(validateRegistration(validRegistration()), {})
  assert.ok(validateRegistration({ ...validRegistration(), name: '  ' }).name)
  assert.ok(validateRegistration({ ...validRegistration(), email: 'nope' }).email)
  assert.ok(validateRegistration({ ...validRegistration(), name: 'x'.repeat(81) }).name)
})

test('proposal requires title, abstract, bio, format and level', () => {
  const e = validateProposal({ ...validProposal(), title: '', abstract: '', bio: '', format: '', level: '' })
  for (const k of ['title', 'abstract', 'bio', 'format', 'level']) assert.ok(e[k], k)
})

test('proposal title with a link is rejected (mirrors the API)', () => {
  const base = validProposal()
  for (const title of ['Click http://phish.example now', 'See https://x.in', 'Visit www.evil.example', 'Go to evil.com today']) {
    assert.equal(validateProposal({ ...base, title }).title, 'Please remove links from the title.', title)
  }
  assert.deepEqual(validateProposal({ ...base, title: 'Modern C++ in Node.js land: std::format' }), {})
})
