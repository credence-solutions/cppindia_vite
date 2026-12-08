// Dynamic registration + CFP forms need the backend. The live GitHub Pages
// build leaves this unset and keeps today's static behaviour.
export const FORMS_BACKEND = import.meta.env.VITE_FORMS_BACKEND === 'true'
