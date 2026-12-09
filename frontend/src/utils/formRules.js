// Client-side form rules mirroring the backend limits. No Vite imports so it
// loads under `node --test`. Lengths count code points, like the API does.
export const LIMITS = {
  name: 80,
  organisation: 120,
  heard_from: 120,
  title: 150,
  abstract: 2000,
  bio: 1000,
  co_speakers: 200,
  previous_talks_url: 300,
  topics: 5,
}

export const TOPICS = [
  'Modern C++ (C++20/23)', 'Concurrency & Parallelism', 'Template Metaprogramming',
  'Performance & Profiling', 'Build Systems & Tooling', 'Embedded C++',
  'Design Patterns', 'Testing & TDD', 'Compilers & Optimization',
  'Real-world Case Studies', 'Cross-platform Development', 'Memory Management',
]

export const charCount = (s) => [...(s ?? '')].length

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
// Same as the API's link rule (backend src/common/text.py _URL_RE).
const LINK = /https?:\/\/|www\.|\S\.(com|in|org|net|io|xyz|co|ly|me|app)\b/i
const str = (v) => (typeof v === 'string' ? v : '')

function required(errors, form, key, label) {
  const v = str(form[key]).trim()
  if (!v) errors[key] = `${label} is required.`
  else if (charCount(form[key]) > LIMITS[key]) errors[key] = `${label} must be at most ${LIMITS[key]} characters.`
}

function optional(errors, form, key, label) {
  if (charCount(form[key]) > LIMITS[key]) errors[key] = `${label} must be at most ${LIMITS[key]} characters.`
}

function common(errors, form) {
  required(errors, form, 'name', 'Name')
  const email = str(form.email).trim()
  if (!email) errors.email = 'Email is required.'
  else if (!EMAIL.test(email)) errors.email = 'Enter a valid email address.'
  if (form.coc_accepted !== true) errors.coc_accepted = 'You must accept the Code of Conduct.'
}

export function validateRegistration(form) {
  const errors = {}
  common(errors, form)
  optional(errors, form, 'organisation', 'Organisation')
  optional(errors, form, 'heard_from', 'This field')
  return errors
}

export function validateProposal(form) {
  const errors = {}
  common(errors, form)
  required(errors, form, 'title', 'Title')
  if (!errors.title && LINK.test(str(form.title))) errors.title = 'Please remove links from the title.'
  required(errors, form, 'abstract', 'Abstract')
  required(errors, form, 'bio', 'Bio')
  if (!form.format) errors.format = 'Choose a format.'
  if (!form.level) errors.level = 'Choose a level.'
  optional(errors, form, 'co_speakers', 'Co-speakers')
  const url = str(form.previous_talks_url).trim()
  if (url) {
    if (!/^https?:\/\//i.test(url)) errors.previous_talks_url = 'Link must start with http:// or https://.'
    else if (charCount(url) > LIMITS.previous_talks_url) errors.previous_talks_url = `Link must be at most ${LIMITS.previous_talks_url} characters.`
  }
  if ((form.topics || []).length > LIMITS.topics) errors.topics = `Choose at most ${LIMITS.topics} topics.`
  return errors
}
