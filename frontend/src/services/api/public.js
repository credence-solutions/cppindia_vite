import { api } from './index.js'

const P = '/public'
const enc = encodeURIComponent

export const getRegistrationStatus = (eventId) => api.get(`${P}/events/${enc(eventId)}/registration`)
export const submitRegistration = (eventId, payload) => api.post(`${P}/events/${enc(eventId)}/registrations`, payload)
export const getOpenCfps = () => api.get(`${P}/cfp`)
export const submitProposal = (slug, payload) => api.post(`${P}/cfp/${enc(slug)}/proposals`, payload)
export const verifyToken = (token) => api.post(`${P}/verify`, { token })
export const cancelRegistration = (token) => api.post(`${P}/registrations/cancel`, { token })
export const withdrawProposal = (token) => api.post(`${P}/proposals/withdraw`, { token })
export const getUnsubscribe = (token) => api.get(`${P}/unsubscribe`, { query: { t: token } })
export const unsubscribe = (token) => api.post(`${P}/unsubscribe`, { token })
