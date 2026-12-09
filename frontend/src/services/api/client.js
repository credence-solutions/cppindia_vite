// =============================================================================
// API client — thin fetch wrapper for the FastAPI backend.
//
// No Vite/Pinia imports so it loads under `node --test`; index.js wires it to
// the auth store.
// =============================================================================

export class ApiError extends Error {
  constructor(message, { status = 0, code = 'UNKNOWN', fields = null } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.fields = fields
  }
}

function buildUrl(baseUrl, path, query) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query || {})) {
    if (value !== undefined && value !== null && value !== '') params.append(key, value)
  }
  const qs = params.toString()
  return `${baseUrl}${path}${qs ? `?${qs}` : ''}`
}

async function parseBody(res) {
  const text = await res.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return null
  }
}

export function createApiClient({
  baseUrl = '/api/v1',
  fetchImpl = (...args) => fetch(...args),
  getCsrfToken = () => null,
  onUnauthorized = () => {},
} = {}) {
  async function send(method, path, { query, body } = {}) {
    const headers = {}
    const init = { method, credentials: 'include', headers }
    if (body !== undefined) {
      headers['Content-Type'] = 'application/json'
      init.body = JSON.stringify(body)
    }
    const csrf = method === 'GET' ? null : getCsrfToken()
    if (csrf) headers['X-CSRF-Token'] = csrf

    let res
    try {
      res = await fetchImpl(buildUrl(baseUrl, path, query), init)
    } catch {
      throw new ApiError('Could not reach the server. Check your connection and try again.', {
        status: 0,
        code: 'NETWORK_ERROR',
      })
    }

    if (!res.ok) {
      if (res.status === 401) onUnauthorized()
      const data = await parseBody(res)
      const err = data && data.error
      throw new ApiError((err && err.message) || `Request failed (${res.status})`, {
        status: res.status,
        code: (err && err.code) || 'UNKNOWN',
        fields: (err && err.fields) || null,
      })
    }
    return res
  }

  const json = async (method, path, opts) => parseBody(await send(method, path, opts))

  return {
    get: (path, { query } = {}) => json('GET', path, { query }),
    post: (path, body) => json('POST', path, { body }),
    put: (path, body) => json('PUT', path, { body }),
    patch: (path, body) => json('PATCH', path, { body }),
    del: (path) => json('DELETE', path),
    async download(path) {
      const res = await send('GET', path)
      const disposition = res.headers.get('Content-Disposition') || ''
      // filename*=UTF-8''... is percent-encoded; a plain filename="..." is literal.
      let filename = null
      const ext = /filename\*=(?:UTF-8|utf-8)''([^;]+)/i.exec(disposition)
      if (ext) {
        try {
          filename = decodeURIComponent(ext[1].trim())
        } catch {
          filename = ext[1].trim()
        }
      } else {
        const plain = /filename="?([^";]+)"?/i.exec(disposition)
        if (plain) filename = plain[1]
      }
      return { blob: await res.blob(), filename }
    },
  }
}
