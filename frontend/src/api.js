/** Which portal this page is: /customer (default, also "/"), /engineer or /admin. Each keeps its own sign-in. */
export const portal = (() => {
  const seg = location.pathname.split('/')[1]
  return ['engineer', 'admin'].includes(seg) ? seg : 'customer'
})()
const TOKEN_KEY = `inb-auth-${portal}`

export function getAuth() {
  try { return JSON.parse(localStorage.getItem(TOKEN_KEY)) } catch { return null }
}
export function setAuth(auth) {
  if (auth) localStorage.setItem(TOKEN_KEY, JSON.stringify(auth))
  else localStorage.removeItem(TOKEN_KEY)
  window.dispatchEvent(new Event('inb-auth'))
}
function headers(extra = {}) {
  const auth = getAuth()
  return auth?.token ? { ...extra, Authorization: `Bearer ${auth.token}` } : extra
}
/** Add the sign-in token to a link that opens in a new tab (guide PDFs). */
export const withToken = url => { const t = getAuth()?.token; return t ? `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(t)}` : url }

function expired(r) {
  if (r.status === 401 && getAuth()) setAuth(null)   // token expired or server restarted with a new secret: sign in again
}

export async function login(username, password) {
  const r = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password, portal }) })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Sign-in failed')
  setAuth(data)
  return data
}

export async function getJSON(url) {
  let r
  try { r = await fetch(url, { headers: headers() }) } catch { throw new Error(chatErrorMessage(0)) }
  expired(r)
  if (!r.ok) {
    const detail = (await r.json().catch(() => ({}))).detail
    throw new Error(r.status === 401 ? 'Your sign-in has expired. Please sign in again.'
      : r.status === 403 ? 'This account is not allowed to see this page. Sign in as the admin.'
      : typeof detail === 'string' ? detail : chatErrorMessage(r.status))
  }
  return r.json()
}

export async function postJSON(url, body) {
  const r = await fetch(url, { method: 'POST', headers: headers({ 'Content-Type': 'application/json' }), body: JSON.stringify(body) })
  expired(r)
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(typeof data.detail === 'string' ? data.detail : r.statusText)
  return data
}

/** POST and read server-sent events; calls onEvent for every event. */
/** A message a person can act on, for a chat request that did not get an answer. */
export function chatErrorMessage(status, detail) {
  if (status === 401) return 'Your sign-in has expired. Please sign in again and resend your question.'
  if (status === 429) return detail || 'Too many questions in a short time. Please wait a moment and try again.'
  if (status === 0 || status === 502 || status === 503 || status === 504)
    return 'The help desk server could not be reached (it may be restarting). Please try again in a moment.'
  if (status >= 500) return 'The help desk hit an error while answering. Please try again; if it keeps happening, restart the app.'
  return detail || `The help desk could not answer (error ${status}). Please try again.`
}

export async function streamChat(body, onEvent, signal) {
  let r
  try {
    r = await fetch('/api/chat/stream', {
      method: 'POST', headers: headers({ 'Content-Type': 'application/json' }), body: JSON.stringify(body), signal,
    })
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new Error(chatErrorMessage(0))
  }
  expired(r)
  if (!r.ok) {
    const data = await r.json().catch(() => ({}))
    const detail = typeof data.detail === 'string' ? data.detail : data.detail?.[0]?.msg
    throw new Error(chatErrorMessage(r.status, detail))
  }
  const reader = r.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let i
    while ((i = buffer.indexOf('\n\n')) >= 0) {
      const chunk = buffer.slice(0, i).trim()
      buffer = buffer.slice(i + 2)
      if (chunk.startsWith('data:')) onEvent(JSON.parse(chunk.slice(5)))
    }
  }
}

export const fmt = {
  pct: (v, d = 0) => (v == null ? '–' : `${(v * 100).toFixed(d)}%`),
  ms: v => (v == null ? '–' : v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${Math.round(v)} ms`),
  num: (v, d = 0) => (v == null ? '–' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d, minimumFractionDigits: d })),
  usd: v => (v == null ? '–' : `$${Number(v).toFixed(5)}`),
}

// Each page load is a new conversation, so a freshly opened page always starts with a blank chat.
// The id lives only in memory: it holds for the whole visit (a hand-over, a guide opened in the chat), never across loads.
export function newSession() {
  return 's-' + Math.random().toString(36).slice(2, 10)
}
export const sessionId = newSession()
try { localStorage.removeItem(`helpdesk-session-${portal}`) } catch { /* older builds kept the id here */ }
