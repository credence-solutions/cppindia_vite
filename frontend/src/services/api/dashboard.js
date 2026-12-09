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

// --- Events and registrations (/admin) ---
export const listEvents = () => api.get('/admin/events')
export const getEvent = (id) => api.get(`/admin/events/${enc(id)}`)
export const upsertEvent = (id, data) => api.put(`/admin/events/${enc(id)}`, data)
export const listRegistrations = (id) => api.get(`/admin/events/${enc(id)}/registrations`)
export const downloadRegistrationsCsv = (id) => api.download(`/admin/events/${enc(id)}/registrations.csv`)
export const sendReminder = (id, expectedRecipients) =>
  api.post(`/admin/events/${enc(id)}/reminder`, { expected_recipients: expectedRecipients })
export const notifyChange = (id, kind, expectedRecipients) =>
  api.post(`/admin/events/${enc(id)}/notify-change`, { kind, expected_recipients: expectedRecipients })

// --- Announcements ---
export const listAnnouncements = () => api.get('/admin/announcements')
export const createAnnouncement = (data) => api.post('/admin/announcements', data)
export const getAnnouncement = (id) => api.get(`/admin/announcements/${enc(id)}`)
export const updateAnnouncement = (id, data) => api.patch(`/admin/announcements/${enc(id)}`, data)
export const testAnnouncement = (id) => api.post(`/admin/announcements/${enc(id)}/test`)
export const sendAnnouncement = (id) => api.post(`/admin/announcements/${enc(id)}/send`, { confirm: 'SEND' })

// --- Staff ---
export const listStaff = () => api.get('/admin/staff')
export const inviteStaff = (data) => api.post('/admin/staff', data)
export const updateStaff = (id, data) => api.patch(`/admin/staff/${enc(id)}`, data)
export const resetStaff2fa = (id) => api.post(`/admin/staff/${enc(id)}/reset-2fa`)

// --- Audit and email preferences ---
// `before` is the opaque next_before cursor, passed back unchanged.
export const listAudit = ({ action, before } = {}) => api.get('/admin/audit', { query: { action, before } })
export const getEmailStats = () => api.get('/admin/email-stats')
export const suppressEmail = (email) => api.post('/admin/email-preferences/suppress', { email })
