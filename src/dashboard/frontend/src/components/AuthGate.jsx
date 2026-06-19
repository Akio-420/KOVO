import React, { useState, useEffect, useCallback } from 'react'
import { getToken, setToken } from '../lib/auth'

// Gates the dashboard behind the bearer token the hardened gateway requires.
// It PROBES /api/status rather than just checking for a stored token, so:
//   * in dev (Vite proxy injects auth) the probe returns 200 → no prompt;
//   * in production with no/invalid token the probe returns 401 → prompt.
export default function AuthGate({ children }) {
  const [state, setState] = useState('checking') // checking | ok | needauth
  const [value, setValue] = useState('')
  const [error, setError] = useState('')

  const probe = useCallback(async () => {
    setState('checking')
    try {
      // window.fetch is intercepted to attach the stored token automatically.
      const res = await fetch('/api/status', { headers: getToken() ? { Authorization: 'Bearer ' + getToken() } : {} })
      setState(res.status === 401 ? 'needauth' : 'ok')
    } catch {
      // Network error → let the app render and surface its own connection state.
      setState('ok')
    }
  }, [])

  useEffect(() => { probe() }, [probe])

  if (state === 'ok') return children
  if (state === 'checking') {
    return <div className="min-h-screen bg-gray-50 dark:bg-gray-950" />
  }

  const submit = async (e) => {
    e.preventDefault()
    const t = value.trim()
    if (!t) return
    setToken(t)
    setError('')
    const res = await fetch('/api/status', { headers: { Authorization: 'Bearer ' + t } })
    if (res.status === 401) { setError('Invalid token.'); return }
    setState('ok')
  }

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-50 dark:bg-gray-950 p-4">
      <form
        onSubmit={submit}
        className="w-full max-w-sm rounded-2xl border border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 p-6 shadow-sm"
      >
        <div className="flex items-center gap-2 mb-1">
          <div className="h-8 w-8 rounded-lg bg-brand-500" />
          <h1 className="text-lg font-semibold text-gray-900 dark:text-gray-100">KOVO</h1>
        </div>
        <p className="text-sm text-gray-500 dark:text-gray-400 mb-4">
          Enter your dashboard token to continue.
        </p>
        <input
          type="password"
          autoFocus
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="dashboard token"
          className="w-full rounded-lg border border-gray-300 dark:border-gray-700 bg-transparent px-3 py-2 text-sm text-gray-900 dark:text-gray-100 outline-none focus:ring-2 focus:ring-brand-500"
        />
        {error && <p className="mt-2 text-xs text-red-500">{error}</p>}
        <button
          type="submit"
          className="mt-3 w-full rounded-lg bg-brand-500 px-3 py-2 text-sm font-medium text-white hover:bg-brand-600 transition-colors"
        >
          Unlock
        </button>
        <p className="mt-3 text-xs text-gray-400">
          Find it on the host: <code>config/.dashboard_token</code>
        </p>
      </form>
    </div>
  )
}
