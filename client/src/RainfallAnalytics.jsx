import { useEffect, useMemo, useState } from 'react'
import api from './data/api'
import {
  AlertTriangle,
  CalendarDays,
  Download,
  FileText,
  MapPinned,
  RefreshCw,
  Save,
  Satellite,
  Wind,
} from 'lucide-react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip as ChartTooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from 'react-leaflet'
import { ANALYTICS_LOCATIONS, CITIES } from './data/tamilNaduLocations'
import { downloadFloodguardHtmlReport } from './data/floodguardReport'
import { createRainfallCsv } from './data/rainfallCsv'
import './RainfallAnalytics.css'

function MapUpdater({ position }) {
  const map = useMap()
  useEffect(() => {
    map.flyTo(position, 8, { duration: 0.8 })
  }, [map, position])
  return null
}

function formatMillimeters(value, digits = 2) {
  if (!Number.isFinite(value)) return 'Unavailable'
  const factor = 10 ** digits
  const rounded = Math.round((value + Number.EPSILON) * factor) / factor
  return `${rounded.toFixed(digits)} mm`
}

function formatTimestamp(value) {
  if (!value) return 'Unavailable'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Unavailable'
    : `${date.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' })} UTC`
}

function formatObservationTime(value) {
  if (!value) return 'Unavailable'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Unavailable'
    : date.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })
}

function coverageText(summary, satellite = false) {
  if (!summary) return 'Unavailable'
  const available = satellite ? summary.available_intervals : summary.available_hours
  const expected = satellite ? summary.expected_intervals : summary.expected_hours
  return `${available}/${expected} valid ${satellite ? '30-minute intervals' : 'hours'}`
}

function SummaryCard({ label, item, satellite, detail }) {
  const source = satellite ? item?.imerg : item?.open_meteo
  return (
    <article className="rainfall-summary-card">
      <div className="rainfall-card-heading">
        <span>{label}</span>
        <span className={satellite ? 'rainfall-source-pill satellite' : 'rainfall-source-pill model'}>
          {satellite ? 'IMERG satellite' : 'Open-Meteo model'}
        </span>
      </div>
      <strong>{formatMillimeters(source?.value_mm)}</strong>
      <span className="rainfall-card-detail">{detail}</span>
      <span className="rainfall-card-coverage">
        Coverage: {coverageText(source, satellite)}
        {source && !source.complete ? ' · total withheld' : ''}
      </span>
    </article>
  )
}

function RainfallAnalytics({ initialCity, onCityChange }) {
  const [districtLocationId, setDistrictLocationId] = useState(null)
  const [historicalDate, setHistoricalDate] = useState('')
  const [refreshKey, setRefreshKey] = useState(0)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [saveMessage, setSaveMessage] = useState('')
  const [saving, setSaving] = useState(false)

  const selectedLocation = useMemo(
    () => districtLocationId
      ? ANALYTICS_LOCATIONS.find((location) => location.id === districtLocationId) ?? ANALYTICS_LOCATIONS[0]
      : ANALYTICS_LOCATIONS.find((location) => location.type === 'City' && location.name === initialCity?.name) ?? CITIES[0],
    [districtLocationId, initialCity],
  )
  const today = new Date().toISOString().slice(0, 10)

  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams({
      lat: String(selectedLocation.lat),
      lon: String(selectedLocation.lon),
      name: selectedLocation.name,
    })
    if (historicalDate) query.set('end_date', historicalDate)

    async function loadRainfall() {
      setLoading(true)
      setError('')
      setData(null)
      try {
        const response = await api.get(`/api/analytics/rainfall?${query}`, {
          timeout: 180000,
          signal: controller.signal,
        })
        setData(response.data)
      } catch (requestError) {
        if (controller.signal.aborted) return
        const responseMessage = requestError?.response?.data?.error
        const message = responseMessage
          || (requestError?.response?.status
            ? `Rainfall service returned HTTP ${requestError.response.status}.`
            : 'Could not reach the FloodGuard rainfall backend. Start the Python service and try again.')
        setError(message)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    loadRainfall()
    return () => controller.abort()
  }, [selectedLocation, historicalDate, refreshKey])

  const chartSeries = useMemo(() => (
    data?.daily_trend?.map((item) => ({
      date: item.date.slice(5),
      satellite: item.imerg.value_mm,
      model: item.open_meteo.value_mm,
    })) ?? []
  ), [data])

  const intensitySeries = useMemo(() => (
    data?.intensity_series?.map((item) => ({
      ...item,
      time: formatObservationTime(item.time_end_utc),
    })) ?? []
  ), [data])

  const selectLocation = (location) => {
    if (location.type === 'District reference') {
      setDistrictLocationId(location.id)
      return
    }
    setDistrictLocationId(null)
    onCityChange?.(location)
  }

  const exportCsv = () => {
    if (!data) return
    const blob = new Blob([createRainfallCsv(data)], { type: 'text/csv;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `floodguard-imerg-${selectedLocation.name.toLowerCase().replaceAll(' ', '-')}-${data.analysis_window_end_utc.slice(0, 10)}.csv`
    anchor.hidden = true
    document.body.append(anchor)
    anchor.click()
    anchor.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  const exportReport = () => {
    if (data) downloadFloodguardHtmlReport(data)
    if (data) {
      saveRecord('report', `Rainfall report · ${selectedLocation.name}`, {
        report_type: 'rainfall',
        location: selectedLocation.name,
        analysis_window_end_utc: data.analysis_window_end_utc,
        retrieved_at: data.retrieved_at,
        sources: data.sources,
        accumulations: data.accumulations,
      })
    }
  }

  async function saveRecord(kind, title, payload) {
    setSaving(true)
    setSaveMessage('')
    try {
      await api.post('/api/user/records', { kind, title, payload }, { timeout: 15000 })
      setSaveMessage(`${kind === 'report' ? 'Report metadata' : 'Analysis'} saved to your account.`)
    } catch (requestError) {
      setSaveMessage(requestError?.response?.data?.error || 'Sign in to save this item to your account.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="rainfall-analytics">
      <div className="rainfall-page-heading">
        <div>
          <p>NASA GPM · NUMERICAL PRECIPITATION</p>
          <h2>Rainfall analytics</h2>
          <span>Satellite-derived estimates and weather-model estimates are shown separately.</span>
        </div>
        <div className="rainfall-page-actions">
          <button
            className="rainfall-action-button"
            onClick={() => data && saveRecord('rainfall_analysis', `IMERG analysis · ${selectedLocation.name}`, data)}
            disabled={!data || saving}
          >
            <Save size={16} /> {saving ? 'Saving...' : 'Save analysis'}
          </button>
          <button className="rainfall-action-button" onClick={exportReport} disabled={!data}>
            <FileText size={16} /> Export report
          </button>
          <button className="rainfall-action-button" onClick={exportCsv} disabled={!data}>
            <Download size={16} /> Export CSV
          </button>
          <button className="rainfall-action-button primary" onClick={() => setRefreshKey((value) => value + 1)} disabled={loading}>
            <RefreshCw size={16} className={loading ? 'rainfall-spin' : ''} /> Refresh data
          </button>
        </div>
      </div>

      {saveMessage && <div className="rainfall-request-state" role="status">{saveMessage}</div>}

      <section className="rainfall-control-panel">
        <label className="rainfall-location-select">
          <MapPinned size={17} />
          <span>City or district reference</span>
          <select value={selectedLocation.id} onChange={(event) => {
            const location = ANALYTICS_LOCATIONS.find((item) => item.id === event.target.value)
            if (location) selectLocation(location)
          }}>
            <optgroup label="District headquarters/reference locations">
              {ANALYTICS_LOCATIONS.filter((item) => item.type === 'District reference').map((item) => (
                <option key={item.id} value={item.id}>{item.name} district</option>
              ))}
            </optgroup>
            <optgroup label="Cities">
              {ANALYTICS_LOCATIONS.filter((item) => item.type === 'City').map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </optgroup>
          </select>
        </label>
        <label className="rainfall-date-select">
          <CalendarDays size={16} />
          <span>Historical end date</span>
          <input
            type="date"
            min="1998-01-01"
            max={today}
            value={historicalDate}
            onChange={(event) => setHistoricalDate(event.target.value)}
          />
        </label>
        <button className="rainfall-latest-button" onClick={() => setHistoricalDate('')} disabled={!historicalDate}>
          Latest available
        </button>
        <div className="rainfall-request-state" aria-live="polite">
          {loading && <><RefreshCw size={14} className="rainfall-spin" /> Retrieving NASA and Open-Meteo data...</>}
          {!loading && !error && data && <>Analysis window ends {formatObservationTime(data.analysis_window_end_utc)} IST</>}
          {!loading && !error && !data && 'Waiting for data'}
        </div>
      </section>

      {error && (
        <div className="rainfall-error" role="alert">
          <AlertTriangle size={18} />
          <div>
            <strong>Rainfall data unavailable</strong>
            <p>{error}</p>
            {error.includes('token is not configured') && (
              <a href="https://urs.earthdata.nasa.gov/users/new" target="_blank" rel="noreferrer">
                Create a free NASA Earthdata Login account
              </a>
            )}
          </div>
        </div>
      )}

      {loading && (
        <div className="rainfall-loading">
          <RefreshCw size={20} className="rainfall-spin" />
          <strong>Retrieving actual data</strong>
          <span>NASA Early Run granules can require several numerical subset requests. Missing values are not replaced with zero.</span>
        </div>
      )}

      {data && (
        <>
          <section className="rainfall-summary-grid" aria-label="Rainfall accumulation summaries">
            {['24h', '48h', '72h', '168h'].map((period) => (
              <div className="rainfall-period-column" key={period}>
                <SummaryCard
                  label={period === '168h' ? '7-day accumulation' : `${period.replace('h', '')}-hour accumulation`}
                  item={data.accumulations[period]}
                  satellite
                  detail="Accumulated from 30-minute IMERG rates"
                />
                <SummaryCard
                  label={period === '168h' ? '7-day accumulation' : `${period.replace('h', '')}-hour accumulation`}
                  item={data.accumulations[period]}
                  detail="Hourly model precipitation amounts"
                />
              </div>
            ))}
          </section>

          <section className="rainfall-latest-observation">
            <div className="rainfall-latest-icon"><Satellite size={18} /></div>
            <div>
              <span>Latest IMERG Early Run observation</span>
              <strong>{data.observation.missing ? 'Unavailable' : `${formatMillimeters(data.observation.rate_mm_per_hour, 3)} rate · ${formatMillimeters(data.observation.interval_rain_mm, 3)} for 30 minutes`}</strong>
            </div>
            <div className="rainfall-latest-time">
              <span>Observation interval ending</span>
              <strong>{formatTimestamp(data.observation.time_end_utc)}</strong>
            </div>
            {data.observation.missing && <span className="rainfall-missing-label">Missing / invalid observation</span>}
          </section>

          <section className="rainfall-detail-grid">
            <article className="panel rainfall-chart-panel">
              <div className="panel-header">
                <div><p>SEVEN-DAY COMPARISON</p><h3>Daily accumulation</h3></div>
                <span className="rainfall-unit-note">mm per UTC day · incomplete windows omitted</span>
              </div>
              <div className="rainfall-chart">
                {chartSeries.length ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartSeries} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                      <CartesianGrid stroke="#1b2a3d" strokeDasharray="3 5" vertical={false} />
                      <XAxis dataKey="date" stroke="#64748b" tick={{ fill: '#8a99ab', fontSize: 11 }} tickLine={false} axisLine={false} />
                      <YAxis stroke="#64748b" tick={{ fill: '#8a99ab', fontSize: 11 }} tickLine={false} axisLine={false} unit=" mm" />
                      <ChartTooltip
                        contentStyle={{ background: '#111b2b', border: '1px solid #26374d', borderRadius: 8 }}
                        formatter={(value, name) => [formatMillimeters(value), name === 'satellite' ? 'IMERG satellite estimate' : 'Open-Meteo model estimate']}
                      />
                      <Legend formatter={(value) => value === 'satellite' ? 'IMERG satellite estimate' : 'Open-Meteo model estimate'} />
                      <Bar dataKey="satellite" fill="#22d3ee" radius={[4, 4, 0, 0]} />
                      <Bar dataKey="model" fill="#8b9bb1" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <div className="rainfall-empty-chart">No daily values available for this period.</div>}
              </div>
            </article>

            <article className="panel rainfall-map-panel">
              <div className="panel-header">
                <div><p>POINT SAMPLING</p><h3>{selectedLocation.name}</h3></div>
                <span className="rainfall-map-label">Nearest grid cell</span>
              </div>
              <div className="rainfall-map-wrap">
                <MapContainer
                  center={[selectedLocation.lat, selectedLocation.lon]}
                  zoom={7}
                  minZoom={6}
                  maxZoom={11}
                  scrollWheelZoom
                  className="rainfall-map"
                >
                  <TileLayer
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                  />
                  <MapUpdater position={[selectedLocation.lat, selectedLocation.lon]} />
                  {ANALYTICS_LOCATIONS.map((location) => (
                    <CircleMarker
                      key={location.id}
                      center={[location.lat, location.lon]}
                      radius={location.id === selectedLocation.id ? 8 : location.type === 'City' ? 4 : 3}
                      pathOptions={{
                        color: location.id === selectedLocation.id ? '#a5f3fc' : '#22d3ee',
                        fillColor: location.id === selectedLocation.id ? '#22d3ee' : '#0e7490',
                        fillOpacity: location.id === selectedLocation.id ? 0.95 : 0.65,
                        weight: 1.5,
                      }}
                      eventHandlers={{ click: () => selectLocation(location) }}
                    >
                      <Tooltip>{location.name} · {location.type}</Tooltip>
                    </CircleMarker>
                  ))}
                </MapContainer>
              </div>
              <div className="rainfall-location-coordinates">
                <span>Reference coordinate</span>
                <strong>{selectedLocation.lat.toFixed(4)}°N, {selectedLocation.lon.toFixed(4)}°E</strong>
              </div>
            </article>
          </section>

          <article className="panel rainfall-intensity-panel">
            <div className="panel-header">
              <div><p>RECENT SATELLITE OBSERVATIONS</p><h3>IMERG precipitation rate</h3></div>
              <span className="rainfall-unit-note">Rate in mm/hour · each half-hour amount = rate × 0.5 h</span>
            </div>
            <div className="rainfall-intensity-chart">
              {intensitySeries.length ? (
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={intensitySeries} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                    <CartesianGrid stroke="#1b2a3d" strokeDasharray="3 5" vertical={false} />
                    <XAxis dataKey="time" hide />
                    <YAxis stroke="#64748b" tick={{ fill: '#8a99ab', fontSize: 11 }} tickLine={false} axisLine={false} unit=" mm/h" />
                    <ChartTooltip
                      contentStyle={{ background: '#111b2b', border: '1px solid #26374d', borderRadius: 8 }}
                      formatter={(value) => [value == null ? 'Missing' : `${value} mm/hour`, 'IMERG precipitation rate']}
                    />
                    <Line type="monotone" dataKey="rate_mm_per_hour" name="IMERG rate" stroke="#22d3ee" strokeWidth={2} dot={false} connectNulls={false} />
                  </LineChart>
                </ResponsiveContainer>
              ) : <div className="rainfall-empty-chart">No valid IMERG rate observations are available for this period.</div>}
            </div>
          </article>

          <section className="rainfall-transparency-grid">
            <article className="panel rainfall-transparency-panel">
              <div className="panel-header">
                <div><p>SATELLITE PRODUCT TRANSPARENCY</p><h3>IMERG Early Run</h3></div>
                <span className="rainfall-source-pill satellite"><Satellite size={13} /> NASA GPM</span>
              </div>
              <dl className="rainfall-metadata">
                <div><dt>Product / collection</dt><dd>{data.product.name} · {data.product.collection} · {data.product.version}</dd></div>
                <div><dt>Latest observed interval</dt><dd>{formatTimestamp(data.observation.time_end_utc)}</dd></div>
                <div><dt>Retrieved</dt><dd>{formatTimestamp(data.retrieved_at_utc)}</dd></div>
                <div><dt>Grid / cadence</dt><dd>{data.location.spatial_resolution} · {data.product.temporal_resolution}</dd></div>
                <div><dt>Nominal latency</dt><dd>Approximately {data.product.nominal_latency_hours} hours (product dependent)</dd></div>
                <div><dt>Latest observation age</dt><dd>{Number.isFinite(data.product.actual_latest_latency_hours) ? `${data.product.actual_latest_latency_hours.toFixed(1)} hours` : 'Unavailable'}</dd></div>
                <div><dt>Data completeness</dt><dd>{data.missing_interval_count} missing/invalid intervals across 7-day window</dd></div>
                <div><dt>Spatial method</dt><dd>{data.location.spatial_method}</dd></div>
              </dl>
            </article>

            <article className="panel rainfall-transparency-panel">
              <div className="panel-header">
                <div><p>SEPARATE MODEL COMPARISON</p><h3>Open-Meteo precipitation</h3></div>
                <span className="rainfall-source-pill model"><Wind size={13} /> Model</span>
              </div>
              <dl className="rainfall-metadata">
                <div><dt>Source</dt><dd>{data.model.source}</dd></div>
                <div><dt>Model data retrieved</dt><dd>{formatTimestamp(data.model.retrieved_at_utc)}</dd></div>
                <div><dt>Temporal resolution</dt><dd>{data.model.temporal_resolution}</dd></div>
                <div><dt>Quantity</dt><dd>{data.model.quantity}</dd></div>
                <div><dt>Requested coordinate</dt><dd>{data.location.latitude.toFixed(4)}, {data.location.longitude.toFixed(4)}</dd></div>
                <div><dt>Returned model grid</dt><dd>{Number.isFinite(data.model.model_latitude) && Number.isFinite(data.model.model_longitude) ? `${data.model.model_latitude.toFixed(4)}, ${data.model.model_longitude.toFixed(4)}` : 'Unavailable'}</dd></div>
                <div><dt>Missing data</dt><dd>{data.model_error || 'Missing hours remain unavailable; totals require complete hourly coverage.'}</dd></div>
              </dl>
            </article>
          </section>

          <p className="rainfall-caveat">
            IMERG values are satellite-derived estimates sampled at the nearest grid cell; district selections are not district-wide averages. Open-Meteo values are model estimates. Neither source is an exact ground-station measurement, and rainfall intensity is not a confirmed flood-risk classification.
          </p>
          <p className="rainfall-attribution">
            {data.attribution}{' '}
            <a href={data.product.source_url} target="_blank" rel="noreferrer">NASA GES DISC product documentation</a>
            {' · '}Open-Meteo data via the <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo API</a>.
          </p>
        </>
      )}
    </section>
  )
}

export default RainfallAnalytics
