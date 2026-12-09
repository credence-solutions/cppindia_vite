import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createApiClient, ApiError } from './client.js'

function fakeFetch(calls, status, body, headers = {}) {
  return async (url, init) => {
    calls.push({ url, init })
    return new Response(body === null ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json', ...headers },
    })
  }
}

test('adds CSRF header on POST, not GET', async () => {
  const calls = []
  const api = createApiClient({ fetchImpl: fakeFetch(calls, 200, {}), getCsrfToken: () => 'tok' })
  await api.get('/x')
  await api.post('/y', { a: 1 })
  assert.equal(calls[0].init.headers['X-CSRF-Token'], undefined)
  assert.equal(calls[1].init.headers['X-CSRF-Token'], 'tok')
  assert.equal(calls[1].init.credentials, 'include')
  assert.equal(calls[1].init.body, '{"a":1}')
  assert.equal(calls[1].url, '/api/v1/y')
})

test('get serialises query and skips empty values', async () => {
  const calls = []
  const api = createApiClient({ fetchImpl: fakeFetch(calls, 200, {}) })
  await api.get('/x', { query: { a: 1, b: '', c: null, d: 'x y' } })
  assert.equal(calls[0].url, '/api/v1/x?a=1&d=x+y')
})

test('parses error envelope', async () => {
  const body = { error: { code: 'PROPOSAL_LIMIT', message: 'm', fields: { title: 'bad' } } }
  const api = createApiClient({ fetchImpl: fakeFetch([], 409, body) })
  await assert.rejects(api.post('/p', {}), (e) => {
    assert.ok(e instanceof ApiError)
    assert.equal(e.status, 409)
    assert.equal(e.code, 'PROPOSAL_LIMIT')
    assert.equal(e.message, 'm')
    assert.deepEqual(e.fields, { title: 'bad' })
    return true
  })
})

test('401 calls onUnauthorized', async () => {
  let called = 0
  const api = createApiClient({
    fetchImpl: fakeFetch([], 401, { error: { code: 'UNAUTHENTICATED', message: 'no' } }),
    onUnauthorized: () => called++,
  })
  await assert.rejects(api.get('/x'), (e) => e.status === 401)
  assert.equal(called, 1)
})

test('network failure becomes NETWORK_ERROR', async () => {
  const api = createApiClient({ fetchImpl: async () => { throw new TypeError('fail') } })
  await assert.rejects(api.get('/x'), (e) => e instanceof ApiError && e.status === 0 && e.code === 'NETWORK_ERROR')
})

test('204 resolves to null', async () => {
  const api = createApiClient({ fetchImpl: async () => new Response(null, { status: 204 }) })
  assert.equal(await api.del('/x'), null)
})

test('download returns blob and filename', async () => {
  const fetchImpl = async () =>
    new Response('a,b', { status: 200, headers: { 'Content-Disposition': 'attachment; filename="regs.csv"' } })
  const api = createApiClient({ fetchImpl })
  const { blob, filename } = await api.download('/x')
  assert.equal(filename, 'regs.csv')
  assert.equal(await blob.text(), 'a,b')
})

test('download keeps a plain filename containing % verbatim', async () => {
  const fetchImpl = async () =>
    new Response('a', { status: 200, headers: { 'Content-Disposition': 'attachment; filename="100%.csv"' } })
  const { filename } = await createApiClient({ fetchImpl }).download('/x')
  assert.equal(filename, '100%.csv')
})

test('download decodes an RFC 5987 filename*', async () => {
  const fetchImpl = async () =>
    new Response('a', { status: 200, headers: { 'Content-Disposition': "attachment; filename*=UTF-8''caf%C3%A9.csv" } })
  const { filename } = await createApiClient({ fetchImpl }).download('/x')
  assert.equal(filename, 'café.csv')
})
