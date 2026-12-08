import { api } from './index.js'

const enc = encodeURIComponent

export const inviteStart = (token) => api.post('/auth/invite/start', { token })
export const inviteAccept = (token, password, code) => api.post('/auth/invite/accept', { token, password, code })
export const resetRequest = (email) => api.post('/auth/password-reset/request', { email })
export const resetConfirm = (token, password) => api.post('/auth/password-reset/confirm', { token, password })
export const listSessions = () => api.get('/auth/sessions')
export const revokeSession = (publicId) => api.del(`/auth/sessions/${enc(publicId)}`)
