// Dashboard authentication (production-grade, not dev-proxy-dependent).
//
// The hardened gateway requires `Authorization: Bearer <token>` on every /api
// route and a `?token=` query param on the chat WebSocket. This module:
//   * stores the token in localStorage,
//   * installs a global fetch interceptor that attaches the header to all
//     same-origin /api requests (so every page + useApi is covered without
//     editing each call site),
//   * auto-clears the token and reloads on a 401 (re-prompts via <AuthGate/>),
//   * exposes wsUrl() to build an authenticated WebSocket URL.
//
// In dev the Vite proxy also injects the header; the two are harmless together.

const KEY = 'kovo_token'

export function getToken() {
  try { return localStorage.getItem(KEY) || '' } catch { return '' }
}
export function setToken(t) {
  try { localStorage.setItem(KEY, (t || '').trim()) } catch { /* ignore */ }
}
export function clearToken() {
  try { localStorage.removeItem(KEY) } catch { /* ignore */ }
}

function isApiUrl(url) {
  if (!url) return false
  try {
    const u = new URL(url, window.location.origin)
    return u.origin === window.location.origin && u.pathname.startsWith('/api')
  } catch {
    return typeof url === 'string' && url.startsWith('/api')
  }
}

let _installed = false
export function installFetchAuth() {
  if (_installed) return
  _installed = true
  const orig = window.fetch.bind(window)
  window.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : (input && input.url)
    if (isApiUrl(url)) {
      const token = getToken()
      if (token) {
        const headers = new Headers((init && init.headers) || (input && input.headers) || {})
        if (!headers.has('Authorization')) headers.set('Authorization', 'Bearer ' + token)
        init = { ...init, headers }
      }
    }
    const res = await orig(input, init)
    // A 401 with a token that WAS sent means the stored token is stale → clear
    // it and reload back to the gate. A 401 with no token is expected when auth
    // is required (dev proxy absent) — leave it for <AuthGate/> to handle, no reload.
    if (res.status === 401 && isApiUrl(url) && getToken()) {
      clearToken()
      if (!window.__kovoAuthReloading) {
        window.__kovoAuthReloading = true
        setTimeout(() => window.location.reload(), 50)
      }
    }
    return res
  }
}

// Build an authenticated WebSocket URL (token in query, per the gateway contract).
export function wsUrl(path) {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const token = getToken()
  const sep = path.includes('?') ? '&' : '?'
  return `${proto}//${window.location.host}${path}${token ? sep + 'token=' + encodeURIComponent(token) : ''}`
}
