import { api } from './index.js'

const enc = encodeURIComponent

export const inviteStart = (token) => api.post('/auth/invite/start', { token })
export const inviteAccept = (token, password, code) => api.post('/auth/invite/accept', { token, password, code })
export const resetRequest = (email) => api.post('/auth/password-reset/request', { email })
export const resetConfirm = (token, password) => api.post('/auth/password-reset/confirm', { token, password })
export const listSessions = () => api.get('/auth/sessions')
export const revokeSession = (publicId) => api.del(`/auth/sessions/${enc(publicId)}`)

// --- Proposals and CFP calls (/admin) ---
export const listProposals = ({ cfp, status } = {}) => api.get('/admin/proposals', { query: { cfp, status } })
export const getProposal = (id) => api.get(`/admin/proposals/${enc(id)}`)
export const addNote = (id, body) => api.post(`/admin/proposals/${enc(id)}/notes`, { body })
export const decideProposal = (id, status) => api.patch(`/admin/proposals/${enc(id)}`, { status })
export const notifyProposals = (ids) => api.post('/admin/proposals/notify', { ids })
export const listCfps = () => api.get('/admin/cfp')
export const createCfp = (data) => api.post('/admin/cfp', data)
export const updateCfp = (slug, data) => api.patch(`/admin/cfp/${enc(slug)}`, data)
export const getEmailLog = (relatedType, relatedId) =>
  api.get('/admin/email-log', { query: { related_type: relatedType, related_id: relatedId } })
export const resendEmail = (logId) => api.post(`/admin/email-log/${enc(logId)}/resend`)
