import { useEffect, useState } from 'react'
import { LogIn, LogOut, UserRound, X } from 'lucide-react'
import api from './data/api'
import './AuthWidget.css'

function AuthWidget({ onUserChange, required = false, initialUser = null }) {
  const [user, setUser] = useState(initialUser)
  const [checking, setChecking] = useState(required)
  const [open, setOpen] = useState(required)
  const [mode, setMode] = useState('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    api.get('/api/auth/me', { timeout: 10000 })
      .then(({ data }) => {
        if (!cancelled) {
          setUser(data.user ?? null)
          onUserChange?.(data.user ?? null)
        }
      })
      .catch((requestError) => {
        if (!cancelled && requestError?.response?.status !== 401) {
          setError(requestError?.response?.data?.error || 'Account service is unavailable.')
        }
        if (!cancelled && requestError?.response?.status === 401) onUserChange?.(null)
      })
      .finally(() => {
        if (!cancelled) setChecking(false)
      })
    return () => {
      cancelled = true
    }
  }, [onUserChange])

  const submit = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const endpoint = mode === 'register' ? '/api/auth/register' : '/api/auth/login'
      const { data } = await api.post(endpoint, { username, password }, { timeout: 15000 })
      setUser(data.user ?? null)
      onUserChange?.(data.user ?? null)
      setPassword('')
      setOpen(false)
    } catch (requestError) {
      setError(requestError?.response?.data?.error || 'Could not complete the account request.')
    } finally {
      setBusy(false)
    }
  }

  const signOut = async () => {
    setBusy(true)
    setError('')
    try {
      await api.post('/api/auth/logout', {}, { timeout: 10000 })
      setUser(null)
      onUserChange?.(null)
    } catch (requestError) {
      setError(requestError?.response?.data?.error || 'Could not end the account session.')
    } finally {
      setBusy(false)
    }
  }

  if (required && checking) {
    return (
      <section className="account-dialog" role="status">
        Checking account session...
      </section>
    )
  }

  return (
    <>
      {user ? (
        <div className="account-control">
          <span className="account-name"><UserRound size={15} />{user.username}</span>
          <button className="account-button" type="button" onClick={signOut} disabled={busy}>
            <LogOut size={15} /> Sign out
          </button>
        </div>
      ) : !required ? (
        <button className="account-button" type="button" onClick={() => { setOpen(true); setError('') }}>
          <LogIn size={15} /> Sign in
        </button>
      ) : null}

      {(required || open) && (
        <div className={required ? "account-entry-panel" : "account-dialog-backdrop"} onMouseDown={(event) => {
          if (!required && event.target === event.currentTarget && !busy) setOpen(false)
        }}>
          <section className="account-dialog" role={required ? undefined : "dialog"} aria-modal={required ? undefined : true} aria-labelledby="account-dialog-title">
            <div className="account-dialog-heading">
              <div>
                <span>FLOODGUARD ACCOUNT</span>
                <h2 id="account-dialog-title">{mode === 'register' ? 'Create account' : 'Sign in'}</h2>
              </div>
              {!required && (
                <button className="account-close" type="button" onClick={() => setOpen(false)} aria-label="Close account dialog">
                  <X size={18} />
                </button>
              )}
            </div>
            {error && <p className="account-error" role="alert">{error}</p>}
            <form className="account-form" onSubmit={submit}>
              <label>
                Username
                <input
                  autoComplete="username"
                  maxLength={32}
                  minLength={3}
                  required
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                />
              </label>
              <label>
                Password
                <input
                  autoComplete={mode === 'register' ? 'new-password' : 'current-password'}
                  maxLength={128}
                  minLength={mode === 'register' ? 12 : 1}
                  required
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                />
              </label>
              {mode === 'register' && <p className="account-hint">Use at least 12 characters. Passwords are never stored in plain text.</p>}
              <button className="account-submit" type="submit" disabled={busy}>
                {busy ? 'Please wait...' : mode === 'register' ? 'Create account' : 'Sign in'}
              </button>
            </form>
            <button
              className="account-mode-toggle"
              type="button"
              onClick={() => {
                setMode((value) => value === 'register' ? 'login' : 'register')
                setError('')
              }}
            >
              {mode === 'register' ? 'Already have an account? Sign in' : 'Need an account? Create one'}
            </button>
          </section>
        </div>
      )}
    </>
  )
}

export default AuthWidget
