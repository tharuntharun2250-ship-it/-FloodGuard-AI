
import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import api from './data/api'
import './RiverOutlook.css'
import './OfficialAlerts.css'

export default function OfficialAlerts() {

  const [data, setData] = useState(null)
  const [error, setError] = useState(false)
  const [loading, setLoading] = useState(true)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {

    const controller = new AbortController()

    async function load() {
      setLoading(true)
      setError(false)
      setData(null)

      try {
        const response = await api.get('/api/alerts/official', {
          timeout: 150000,
          signal: controller.signal
        })

        if (!controller.signal.aborted) {
          setData(response.data)
        }

      } catch {
        if (!controller.signal.aborted) setError(true)

      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    load()

    return () => controller.abort()

  }, [refresh])


  const [showHistory, setShowHistory] = useState(false)

  useEffect(() => {
    const timer = setInterval(
      () => setRefresh(v => v + 1),
      300000
    )

    return () => clearInterval(timer)
  }, [])

  const records = data?.records || []

  const historical = records.filter(record =>
    ['Expired', 'Superseded or cancelled'].includes(
      record.validity
    )
  )

  const current = records.filter(record =>
    !['Expired', 'Superseded or cancelled'].includes(
      record.validity
    )
  )

  const withinValidity = records.filter(record =>
    record.validity === 'Within stated validity period'
  ).length

  const displayed = showHistory ? historical : current

  const formatDate = (date) => (
    date ? new Date(date).toLocaleString('en-IN') : 'Unknown'
  )

  return (
    <article className="panel river-outlook">

      <div className="panel-header">
        <div>
          <p>GOVERNMENT WARNINGS</p>
          <h2>Official disaster alerts - Tamil Nadu</h2>
        </div>

        <button
          className="model-refresh-button"
          disabled={loading}
          onClick={() => setRefresh(v => v + 1)}
        >
          <RefreshCw size={16} /> Refresh
        </button>
      </div>

      <div className="river-body">

        <p className="river-meta">Source: NDMA SACHET</p>

        <a
          href="https://sachet.ndma.gov.in/"
          target="_blank"
          rel="noreferrer"
          className="official-alert-link"
        >
          Open official disaster alert portal
        </a>

        {loading && <p>Checking official alert documents...</p>}

        {error && (
          <p className="river-notice">
            Alert service unavailable.
            Current warning status is unknown.
          </p>
        )}

        {data && (
          <>
            <p className="river-meta">
              Checked: {formatDate(data.checked_at)}
            </p>

            <p className="river-notice">{data.message}</p>

            {data.status === 'partial' && (
              <p className="river-notice">
                Some alert documents could not be verified.
              </p>
            )}

            {data.records.length === 0 && (
              <p>No verified alert records returned.</p>
            )}

            
            <div className="river-stats">

              <div className="river-stat">
                <span>Within stated validity</span>
                <strong>{withinValidity}</strong>
              </div>

              <div className="river-stat">
                <span>Historical records</span>
                <strong>{historical.length}</strong>
              </div>

              <div className="river-stat">
                <span>Latest retrieved alert issued</span>
                <strong style={{ fontSize: 15 }}>
                  {formatDate(records[0]?.sent)}
                </strong>
              </div>

            </div>

            <div style={{
              display: 'flex',
              gap: 12,
              marginTop: 20,
              flexWrap: 'wrap'
            }}>
              <button
                className="model-refresh-button"
                aria-pressed={!showHistory}
                onClick={() => setShowHistory(false)}
              >
                Current / pending ({current.length})
              </button>

              <button
                className="model-refresh-button"
                aria-pressed={showHistory}
                onClick={() => setShowHistory(true)}
              >
                Alert history ({historical.length})
              </button>
            </div>

            {displayed.length === 0 && (
              <p className="river-notice">
                {showHistory
                  ? 'No historical records returned.'
                  : 'No non-expired records returned. This is not an all-clear.'}
              </p>
            )}

            <p className="river-meta">
              Checks repeat every five minutes while this page is open.
            </p>
<div className="official-alerts-list">
              {displayed.map((record, index) => (
                <section
                  className="official-alert-card"
                  key={record.identifier + '-' + index}
                >
                  <div className="official-alert-heading">
                    <strong>{record.event}</strong>
                    <span>{record.validity}</span>
                  </div>

                  <p>{record.headline}</p>

                  <p className="river-meta">
                    Authority: {record.sender}
                    {' | '}Severity: {record.severity || 'Unknown'}
                    {' | '}Certainty: {record.certainty || 'Unknown'}
                  </p>

                  <p className="river-meta">
                    Affected areas: {record.areas.join('; ')}
                  </p>

                  <p className="river-meta">
                    Issued: {formatDate(record.sent)}
                  </p>

                  <p className="river-meta">
                    Expires: {formatDate(record.expires)}
                  </p>

                  {record.description && (
                    <p>{record.description}</p>
                  )}

                  {record.instruction && (
                    <p className="river-meta">
                      Official instruction: {record.instruction}
                    </p>
                  )}

                  <a
                    href={record.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="official-alert-link"
                  >
                    Original CAP document
                  </a>
                </section>
              ))}
            </div>
          </>
        )}

      </div>
    </article>
  )
}
