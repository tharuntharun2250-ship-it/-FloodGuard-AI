import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, Download, FileClock, FileText, MapPinned, RefreshCw, Trash2, UserRound } from 'lucide-react'
import { CITIES } from './data/tamilNaduLocations'
import api from './data/api'
import './UserWorkspace.css'

function csvCell(value) {
  const text = value == null ? '' : typeof value === 'string' ? value : JSON.stringify(value)
  return `"${text.replaceAll('"', '""')}"`
}

function downloadRecordsCsv(records) {
  const rows = [
    ['id', 'type', 'title', 'created_at', 'payload'],
    ...records.map((record) => [
      record.id,
      record.kind,
      record.title,
      record.created_at,
      record.payload,
    ]),
  ]
  const csv = rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = 'floodguard-saved-records.csv'
  anchor.click()
  URL.revokeObjectURL(url)
}

function UserWorkspace({ page }) {
  const [user, setUser] = useState(null)
  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [search, setSearch] = useState('')
  const [fromDate, setFromDate] = useState('')
  const [toDate, setToDate] = useState('')
  const [selectedCity, setSelectedCity] = useState(CITIES[0].name)
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let cancelled = false
    async function loadUser() {
      try {
        const response = await api.get('/api/auth/me', { timeout: 10000 })
        if (!cancelled) setUser(response.data.user ?? null)
      } catch (requestError) {
        if (!cancelled) {
          setUser(null)
          if (requestError?.response?.status !== 401) {
            setError(requestError?.response?.data?.error || 'Account service is unavailable.')
          }
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    loadUser()
    return () => { cancelled = true }
  }, [refresh])

  useEffect(() => {
    let cancelled = false
    async function loadRecords() {
      if (!user || page === 'settings') {
        setRecords([])
        return
      }
      setLoading(true)
      setError('')
      try {
        const response = await api.get('/api/user/records', {
          params: page === 'reports' ? { kind: 'report' } : {},
          timeout: 15000,
        })
        if (!cancelled) setRecords(response.data.records ?? [])
      } catch (requestError) {
        if (!cancelled) {
          setError(requestError?.response?.data?.error || 'Could not load saved records.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    loadRecords()
    return () => { cancelled = true }
  }, [page, refresh, user])

  const visibleRecords = useMemo(() => records.filter((record) => {
    const text = `${record.title} ${record.kind}`.toLowerCase()
    const date = record.created_at?.slice(0, 10) ?? ''
    return text.includes(search.toLowerCase())
      && (!fromDate || date >= fromDate)
      && (!toDate || date <= toDate)
  }), [records, search, fromDate, toDate])

  const title = page === 'reports' ? 'Reports' : page === 'history' ? 'Analysis history' : 'Account settings'
  const description = page === 'reports'
    ? 'Private report metadata saved to your account.'
    : page === 'history'
      ? 'Rainfall and radar analyses saved to your account.'
      : 'Profile, password, and saved location preferences.'

  async function deleteRecord(recordId) {
    setError('')
    try {
      await api.delete(`/api/user/records/${recordId}`, { timeout: 10000 })
      setRecords((current) => current.filter((record) => record.id !== recordId))
    } catch (requestError) {
      setError(requestError?.response?.data?.error || 'Could not delete the saved record.')
    }
  }

  async function saveLocation(event) {
    event.preventDefault()
    const city = CITIES.find((item) => item.name === selectedCity)
    if (!city) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await api.post('/api/user/records', {
        kind: 'location',
        title: city.name,
        payload: { name: city.name, latitude: city.lat, longitude: city.lon },
      }, { timeout: 10000 })
      setMessage(`${city.name} saved to your account.`)
    } catch (requestError) {
      setError(requestError?.response?.data?.error || 'Could not save this location.')
    } finally {
      setBusy(false)
    }
  }

  async function saveDefaultPreference(event) {
    event.preventDefault()
    const city = CITIES.find((item) => item.name === selectedCity)
    if (!city) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await api.post('/api/user/records', {
        kind: 'preferences',
        title: 'Default monitoring location',
        payload: { default_city: city.name },
      }, { timeout: 10000 })
      setMessage(`${city.name} saved as your preferred monitoring location.`)
    } catch (requestError) {
      setError(requestError?.response?.data?.error || 'Could not save your preference.')
    } finally {
      setBusy(false)
    }
  }

  async function changePassword(event) {
    event.preventDefault()
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await api.post('/api/auth/change-password', {
        current_password: currentPassword,
        new_password: newPassword,
      }, { timeout: 15000 })
      setCurrentPassword('')
      setNewPassword('')
      setMessage('Password updated. Other active sessions have been signed out.')
    } catch (requestError) {
      setError(requestError?.response?.data?.error || 'Could not update your password.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="user-workspace panel" aria-labelledby="user-workspace-title">
      <header className="user-workspace-heading">
        <div>
          <p>PRIVATE ACCOUNT DATA</p>
          <h2 id="user-workspace-title">{title}</h2>
          <span>{description}</span>
        </div>
        {page !== 'settings' && (
          <div className="user-workspace-actions">
            <button type="button" className="workspace-button" onClick={() => downloadRecordsCsv(visibleRecords)} disabled={!visibleRecords.length}>
              <Download size={15} /> Export CSV
            </button>
            <button type="button" className="workspace-button" onClick={() => window.print()} disabled={!visibleRecords.length}>
              <FileText size={15} /> Print
            </button>
            <button type="button" className="workspace-button" onClick={() => setRefresh((value) => value + 1)} disabled={loading}>
              <RefreshCw size={15} /> Refresh
            </button>
          </div>
        )}
      </header>

      {error && <div className="workspace-alert" role="alert"><AlertTriangle size={16} />{error}</div>}
      {message && <div className="workspace-success" role="status">{message}</div>}

      {loading && !user ? (
        <div className="workspace-empty"><RefreshCw size={18} className="workspace-spin" /> Restoring account session...</div>
      ) : !user ? (
        <div className="workspace-empty">
          <UserRound size={20} />
          <strong>Sign in to access private account features</strong>
          <span>Use the Sign in control in the top bar to restore your saved analyses and settings.</span>
        </div>
      ) : page === 'settings' ? (
        <div className="workspace-settings-grid">
          <article className="workspace-settings-card">
            <div className="workspace-card-title"><UserRound size={17} /><strong>Profile</strong></div>
            <dl>
              <div><dt>Username</dt><dd>{user.username}</dd></div>
              <div><dt>Account ID</dt><dd>{user.id}</dd></div>
              <div><dt>Session</dt><dd>Signed in · secure HttpOnly JWT cookie</dd></div>
            </dl>
          </article>
          <form className="workspace-settings-card" onSubmit={changePassword}>
            <div className="workspace-card-title"><FileClock size={17} /><strong>Change password</strong></div>
            <label>Current password
              <input autoComplete="current-password" type="password" minLength={1} required value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} />
            </label>
            <label>New password
              <input autoComplete="new-password" type="password" minLength={12} maxLength={1024} required value={newPassword} onChange={(event) => setNewPassword(event.target.value)} />
            </label>
            <button className="workspace-button primary" type="submit" disabled={busy}>{busy ? 'Updating...' : 'Update password'}</button>
          </form>
          <form className="workspace-settings-card" onSubmit={saveLocation}>
            <div className="workspace-card-title"><MapPinned size={17} /><strong>Save a location</strong></div>
            <label>Location
              <select value={selectedCity} onChange={(event) => setSelectedCity(event.target.value)}>
                {CITIES.map((city) => <option key={city.id} value={city.name}>{city.name}</option>)}
              </select>
            </label>
            <button className="workspace-button primary" type="submit" disabled={busy}>{busy ? 'Saving...' : 'Save location'}</button>
          </form>
          <form className="workspace-settings-card" onSubmit={saveDefaultPreference}>
            <div className="workspace-card-title"><MapPinned size={17} /><strong>Monitoring preference</strong></div>
            <label>Default dashboard location
              <select value={selectedCity} onChange={(event) => setSelectedCity(event.target.value)}>
                {CITIES.map((city) => <option key={city.id} value={city.name}>{city.name}</option>)}
              </select>
            </label>
            <button className="workspace-button primary" type="submit" disabled={busy}>{busy ? 'Saving...' : 'Save preference'}</button>
          </form>
        </div>
      ) : (
        <>
          <div className="workspace-filters">
            <label>Search <input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Title or analysis type" /></label>
            <label>From <input type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} /></label>
            <label>To <input type="date" value={toDate} onChange={(event) => setToDate(event.target.value)} /></label>
          </div>
          {loading ? (
            <div className="workspace-empty"><RefreshCw size={18} className="workspace-spin" /> Loading saved records...</div>
          ) : !visibleRecords.length ? (
            <div className="workspace-empty"><FileText size={19} /><strong>No saved records found</strong><span>Save an analysis from Rainfall Analytics or Flood Detection, or export a report.</span></div>
          ) : (
            <div className="workspace-record-list">
              {visibleRecords.map((record) => (
                <article className="workspace-record" key={record.id}>
                  <div className="workspace-record-icon"><FileText size={17} /></div>
                  <div className="workspace-record-main">
                    <strong>{record.title}</strong>
                    <span>{record.kind.replaceAll('_', ' ')} · {new Date(record.created_at).toLocaleString()}</span>
                    <details>
                      <summary>View saved metadata</summary>
                      <pre>{JSON.stringify(record.payload, null, 2)}</pre>
                    </details>
                  </div>
                  <button type="button" className="workspace-delete" onClick={() => deleteRecord(record.id)} aria-label={`Delete ${record.title}`} title="Delete saved record">
                    <Trash2 size={16} />
                  </button>
                </article>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  )
}

export default UserWorkspace
