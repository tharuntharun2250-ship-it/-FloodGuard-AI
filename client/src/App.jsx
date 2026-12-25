import RiskDetails from './RiskDetails'
import { CityFloodCheck, PageGuide } from './FinalMonitoring'
import RegionalFloodMap from './RegionalFloodMap'
import DataSourceCatalog from './DataSourceCatalog'
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import axios from 'axios'
import {
  AlertTriangle,
  BarChart3,
  CloudRain,
  Database,
  Droplets,
  FileClock,
  LayoutDashboard,
  Map as MapIcon,
  Menu,
  RefreshCw,
  ScanLine,
  Satellite,
  Sparkles,
  ThermometerSun,
  Wind,
  X,
} from 'lucide-react'
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from 'react-leaflet'
import 'leaflet/dist/leaflet.css'
import './App.css'
import { CITIES } from './data/tamilNaduLocations'
import AuthWidget from './AuthWidget'
import api from './data/api'

const SatellitePage = lazy(() => import('./SatellitePage'))
const RainfallAnalytics = lazy(() => import('./RainfallAnalytics'))
const RecentEvaluation = lazy(() => import('./RecentEvaluation'))
const OfficialAlerts = lazy(() => import('./OfficialAlerts'))
const RiverOutlook = lazy(() => import('./RiverOutlook'))
const ModelReadiness = lazy(() => import('./ModelReadiness'))
const UserWorkspace = lazy(() => import('./UserWorkspace'))
const WeatherForecastChart = lazy(() => import('./WeatherForecastChart'))

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard },
  { id: 'map', label: 'Flood Map', icon: MapIcon },
  { id: 'weather', label: 'Weather', icon: CloudRain },
  { id: 'sources', label: 'Data Sources', icon: Database },
  { id: 'analytics', label: 'Rainfall Analytics', icon: BarChart3 },
  { id: 'satellite', label: 'Satellite', icon: Satellite },
  { id: 'flood-detection', label: 'Flood Detection', icon: ScanLine },
  { id: 'model-readiness', label: 'AI Risk Assessment', icon: Sparkles },
  { id: 'history', label: 'Analysis History', icon: FileClock },
]

function MapUpdater({ position }) {
  const map = useMap()
  const [latitude, longitude] = position

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      map.invalidateSize({ pan: false })
      map.flyTo([latitude, longitude], 8, { duration: 1.2 })
    })

    const observer = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(() => map.invalidateSize({ pan: false }))
      : null

    observer?.observe(map.getContainer())

    return () => {
      cancelAnimationFrame(frame)
      observer?.disconnect()
    }
  }, [map, latitude, longitude])

  return null
}

function Dashboard({ accountUser, onUserChange }) {

  const [overviewModelReadiness, setOverviewModelReadiness] = useState(null)

  useEffect(() => {
    let cancelled = false

    api.get('/api/model/readiness')
      .then(({ data }) => {
        if (!cancelled) setOverviewModelReadiness(data)
      })
      .catch(() => {
        if (!cancelled) {
          setOverviewModelReadiness({ status: 'request_failed' })
        }
      })

    return () => { cancelled = true }
  }, [])

  const [activeNav, setActiveNav] = useState('overview')
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [selectedCity, setSelectedCity] = useState(CITIES[0])
  const [weather, setWeather] = useState(null)
  const [chartData, setChartData] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [updatedAt, setUpdatedAt] = useState(null)
  const [weatherRefresh, setWeatherRefresh] = useState(0)
  const [preferenceError, setPreferenceError] = useState('')

  const handleUserChange = useCallback((user) => {
    onUserChange(user)
    setPreferenceError('')
  }, [onUserChange])

  useEffect(() => {
    if (!accountUser) return undefined
    const controller = new AbortController()
    async function loadPreferences() {
      try {
        const response = await api.get('/api/user/records', {
          params: { kind: 'preferences' },
          timeout: 10000,
          signal: controller.signal,
        })
        const preferredCity = response.data.records
          ?.find((record) => record.title === 'Default monitoring location')
          ?.payload?.default_city
        const city = CITIES.find((item) => item.name === preferredCity)
        if (city && !controller.signal.aborted) setSelectedCity(city)
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setPreferenceError(requestError?.response?.data?.error || 'Could not load saved location preferences.')
        }
      }
    }
    loadPreferences()
    return () => controller.abort()
  }, [accountUser])

  useEffect(() => {
    const controller = new AbortController()

    async function fetchWeather() {
      setLoading(true)
      setError('')
      setWeather(null)
      setChartData([])
      setUpdatedAt(null)
      try {
        const response = await axios.get('https://api.open-meteo.com/v1/forecast', {
          params: {
            latitude: selectedCity.lat,
            longitude: selectedCity.lon,
            current: 'temperature_2m,relative_humidity_2m,apparent_temperature,rain,precipitation,weather_code,wind_speed_10m',
            hourly: 'precipitation_probability,precipitation',
            daily: 'temperature_2m_max,temperature_2m_min,precipitation_sum,rain_sum',
            timezone: 'Asia/Kolkata',
            forecast_days: 7,
          },
          timeout: 10000,
          signal: controller.signal,
        })

        if (controller.signal.aborted) return
        const data = response.data
        const nextChart = data.hourly.time
          .slice(0, 48)
          .filter((_, index) => index % 6 === 0)
          .map((time, index) => ({
            time: new Date(time).toLocaleTimeString('en-IN', {
              hour: '2-digit',
              minute: '2-digit',
            }),
            rain: data.hourly.precipitation[index * 6],
          }))

        setWeather(data)
        setChartData(nextChart)
        setUpdatedAt(new Date())
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setError(requestError?.response?.status
            ? `Open-Meteo request failed (${requestError.response.status}).`
            : 'Could not reach Open-Meteo. Check your network connection.')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    fetchWeather()
    return () => controller.abort()
  }, [selectedCity, weatherRefresh])

  const navigateTo = (id) => {
    setActiveNav(id)
    setSidebarOpen(false)
    if (!['analytics', 'satellite', 'flood-detection', 'model-readiness', 'history', 'reports', 'settings'].includes(id)) {
      document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
  }

  useEffect(() => {
    if (!['analytics', 'satellite', 'flood-detection', 'model-readiness', 'history', 'reports', 'settings'].includes(activeNav)) return
    document.getElementById(activeNav)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [activeNav])

  const current = weather?.current
  const todayRain = weather?.daily?.rain_sum?.[0]
  const weekRain = useMemo(() => {
    const values = weather?.daily?.rain_sum
    if (!Array.isArray(values) || values.some((value) => !Number.isFinite(value))) return null
    return values.reduce((sum, value) => sum + value, 0)
  }, [weather])
  const weatherTime = current?.time
    ? new Date(`${current.time}:00+05:30`).toLocaleString('en-IN', {
      day: '2-digit',
      month: 'short',
      hour: '2-digit',
      minute: '2-digit',
      timeZone: 'Asia/Kolkata',
    })
    : null

  return (
    <div className="app-shell">
      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-mark"><Droplets size={21} /></div>
          <div>
            <strong>FloodGuard</strong>
            <span>AI</span>
          </div>
          <button className="icon-button close-sidebar" onClick={() => setSidebarOpen(false)} aria-label="Close menu">
            <X size={18} />
          </button>
        </div>

        <nav className="nav-list" aria-label="Primary navigation">
          <p className="nav-heading">MONITOR</p>
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              className={`nav-item ${activeNav === id ? 'active' : ''}`}
              onClick={() => navigateTo(id)}
            >
              <Icon size={18} />
              <span>{label}</span>
            </button>
          ))}

        </nav>

        <div className="sidebar-footer">
          <div className={`system-status ${error ? 'offline' : ''}`}>
            <span />
            {error ? 'Weather feed unavailable' : loading ? 'Connecting to weather' : 'Weather feed available'}
          </div>
        </div>
      </aside>

      {sidebarOpen && <button className="sidebar-backdrop" onClick={() => setSidebarOpen(false)} aria-label="Close menu" />}

      <main className="main-content">
        <header className="topbar">
          <button className="icon-button menu-button" onClick={() => setSidebarOpen(true)} aria-label="Open menu">
            <Menu size={20} />
          </button>
          <div className="page-title">
            <p>TAMIL NADU</p>
            <h1>{activeNav === 'overview' ? 'Flood Monitoring' : NAV_ITEMS.find(({ id }) => id === activeNav)?.label ?? 'Flood Monitoring'}</h1>
          </div>
          <div className="top-actions">
            <AuthWidget initialUser={accountUser} onUserChange={handleUserChange} />
            <label className="city-select">
              <MapIcon size={16} />
              <select
                value={selectedCity.name}
                onChange={(event) => setSelectedCity(CITIES.find((city) => city.name === event.target.value))}
                aria-label="Select city"
              >
                {CITIES.map((city) => <option key={city.name} value={city.name}>{city.name}</option>)}
              </select>
            </label>
            <button className="icon-button refresh-weather" onClick={() => setWeatherRefresh((count) => count + 1)} aria-label="Refresh weather data" title="Refresh weather data">
              <RefreshCw size={17} />
            </button>
          </div>
        </header>

        <div className="dashboard" id="overview">
          {['overview', 'weather'].includes(activeNav) && <section className="status-strip">
            <div>
              <span className="live-dot" />
              <strong>Open-Meteo weather model estimates</strong>
              <span className="status-location">{selectedCity.name}, Tamil Nadu</span>
            </div>
            <div className="update-time">
              <span>Model time (IST)</span>
              <strong>{weatherTime ?? (updatedAt ? 'Time unavailable' : 'Loading...')}</strong>
            </div>
          </section>}

          {['overview', 'weather'].includes(activeNav) && error && <div className="error-banner"><AlertTriangle size={17} />{error}</div>}
          {activeNav === 'overview' && preferenceError && <div className="error-banner"><AlertTriangle size={17} />{preferenceError}</div>}

          {['overview', 'weather'].includes(activeNav) && <section className="metric-grid" aria-label="Current weather metrics">
            <article className="metric-card">
              <div className="metric-icon cyan"><ThermometerSun size={19} /></div>
              <div><p>Temperature</p><h2>{loading ? '--' : Number.isFinite(current?.temperature_2m) ? `${Math.round(current.temperature_2m)}°C` : 'Unavailable'}</h2></div>
              <span className="metric-trend neutral">Feels {loading ? '--' : Number.isFinite(current?.apparent_temperature) ? `${Math.round(current.apparent_temperature)}°` : 'Unavailable'}</span>
            </article>
            <article className="metric-card">
              <div className="metric-icon blue"><CloudRain size={19} /></div>
              <div><p>Rainfall now</p><h2>{loading ? '--' : Number.isFinite(current?.rain) ? `${current.rain} mm` : 'Unavailable'}</h2></div>
              <span className="metric-trend neutral">Today {loading ? '--' : Number.isFinite(todayRain) ? `${todayRain} mm` : 'Unavailable'}</span>
            </article>
            <article className="metric-card">
              <div className="metric-icon violet"><Droplets size={19} /></div>
              <div><p>Humidity</p><h2>{loading ? '--' : Number.isFinite(current?.relative_humidity_2m) ? `${current.relative_humidity_2m}%` : 'Unavailable'}</h2></div>
              <span className="metric-trend neutral">Model value</span>
            </article>
            <article className="metric-card">
              <div className="metric-icon amber"><Wind size={19} /></div>
              <div><p>Wind speed</p><h2>{loading ? '--' : Number.isFinite(current?.wind_speed_10m) ? `${Math.round(current.wind_speed_10m)} km/h` : 'Unavailable'}</h2></div>
              <span className="metric-trend neutral">Surface wind</span>
            </article>
          </section>}

          {['overview', 'map', 'weather'].includes(activeNav) && <section className={`content-grid ${activeNav === 'map' ? 'map-page' : ''} ${activeNav === 'weather' ? 'weather-page' : ''}`}>
            {activeNav === 'map' && (
              <RegionalFloodMap
                selectedCity={selectedCity}
                setSelectedCity={setSelectedCity}
              />
            )}

            {activeNav === 'overview' && <article className="panel map-panel" id="map">
              <div className="panel-header">
                <div><p>GEOGRAPHICAL VIEW</p><h2>Weather Monitoring Locations</h2></div>
                  <div className="map-legend"><span /> City locations</div>
              </div>
              <div className="map-wrap">
                <MapContainer
                  center={[10.8, 78.7]}
                  zoom={7}
                  minZoom={6}
                  maxZoom={12}
                  scrollWheelZoom
                  className="leaflet-map"
                >
                  <TileLayer
                    attribution='&copy; OpenStreetMap'
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                  />
                  <MapUpdater position={[selectedCity.lat, selectedCity.lon]} />
                  {CITIES.map((city) => (
                    <CircleMarker
                      key={city.name}
                      center={[city.lat, city.lon]}
                      radius={city.name === selectedCity.name ? 9 : 6}
                      pathOptions={{
                        color: city.name === selectedCity.name ? '#67e8f9' : '#22d3ee',
                        fillColor: city.name === selectedCity.name ? '#67e8f9' : '#0891b2',
                        fillOpacity: 0.8,
                        weight: 2,
                      }}
                      eventHandlers={{ click: () => setSelectedCity(city) }}
                    >
                      <Tooltip direction="top" offset={[0, -5]} opacity={1}>
                        <strong>{city.name}</strong>
                      </Tooltip>
                    </CircleMarker>
                  ))}
                </MapContainer>
                <div className="map-overlay">
                  <span>SELECTED</span>
                  <strong>{selectedCity.name}</strong>
                  <small>{selectedCity.lat.toFixed(4)}, {selectedCity.lon.toFixed(4)}</small>
                </div>
              </div>
            </article>}

            {activeNav !== 'map' && <article className="panel chart-panel" id="weather">
              <div className="panel-header">
                <div><p>OPEN-METEO FORECAST</p><h2>Next 48 hours</h2></div>
                <div className="chart-total"><span>7-day model total</span><strong>{loading ? '--' : Number.isFinite(weekRain) ? `${weekRain.toFixed(1)} mm` : 'Unavailable'}</strong></div>
              </div>
              <div className="chart-wrap">
                {loading ? (
                  <div className="chart-loading">Loading forecast...</div>
                ) : activeNav === 'weather' ? (
                  <Suspense fallback={<div className="chart-loading">Loading chart...</div>}>
                    <WeatherForecastChart data={chartData} />
                  </Suspense>
                ) : (
                  <button className="chart-lazy-button" onClick={() => navigateTo('weather')}>
                    Open Weather to load the forecast chart
                  </button>
                )}
              </div>
            </article>}
          </section>}

          {['overview', 'sources'].includes(activeNav) && <section className={`lower-grid ${activeNav === 'sources' ? 'sources-page' : ''}`} id="sources">
            <article className="panel source-panel">
              <div className="panel-header">
                <div><p>TRANSPARENCY</p><h2>Data sources</h2></div>
              </div>
              <div className="source-list">
                <div><span className="source-icon"><CloudRain size={17} /></span><div><strong>Open-Meteo</strong><p>Weather model output · {weatherTime ?? 'time unavailable'}</p></div><span className="live-label">MODEL</span></div>
                <div><span className="source-icon"><MapIcon size={17} /></span><div><strong>OpenStreetMap</strong><p>Geographical basemap</p></div><span className="soon-label">MAP</span></div>
                <div><span className="source-icon"><Satellite size={17} /></span><div><strong>NASA GIBS imagery</strong><p>Satellite observation products · date-stamped</p></div><span className="live-label">ACTIVE</span></div>

<div>
  <span className="source-icon muted">
    <BarChart3 size={17} />
  </span>
  <div>
    <strong>Flood model readiness</strong>
    <p>
      {overviewModelReadiness?.evaluation_available
        ? 'Historical model evaluated. Live predictions disabled.'
        : 'No evaluation report currently available.'}
    </p>
  </div>
  <span className={
    overviewModelReadiness?.evaluation_available
      ? 'live-label'
      : 'soon-label'
  }>
    {overviewModelReadiness?.evaluation_available
      ? 'EVALUATED'
      : overviewModelReadiness === null
        ? 'CHECKING'
        : 'UNAVAILABLE'}
  </span>
</div>

              </div>
            </article>

            {activeNav === 'overview' && <article className="panel outlook-panel">
              <div className="panel-header">
                <div><p>SHORT-TERM OUTLOOK</p><h2>Weather overview</h2></div>
              </div>
              <div className="outlook-content">
                <div className="outlook-score">
                  <CloudRain size={28} />
                  <div><span>Open-Meteo model precipitation</span><strong>{loading ? '--' : Number.isFinite(current?.precipitation) ? `${current.precipitation} mm` : 'Unavailable'}</strong></div>
                </div>
                <p className="outlook-note">
                  Weather values are model estimates, not in-situ observations. Satellite observation imagery is shown separately and is not continuously live.
                </p>
              </div>
            </article>}
          </section>}

          {activeNav === "sources" && (
            <DataSourceCatalog />
          )}

          {activeNav === 'analytics' && (
            <div id="analytics" className="lazy-page-slot">
              <Suspense fallback={<div className="page-loading">Loading rainfall analytics...</div>}>
                <RainfallAnalytics
                  initialCity={selectedCity}
                  onCityChange={(city) => setSelectedCity(city)}
                />
              </Suspense>
            </div>
          )}
          {activeNav === 'satellite' && (
            <div id="satellite" className="lazy-page-slot">
              <Suspense fallback={<div className="page-loading">Loading satellite imagery...</div>}>
                <SatellitePage selectedCity={selectedCity} setSelectedCity={setSelectedCity} />
              </Suspense>
            </div>
          )}
          {activeNav === 'flood-detection' && (
            <div id="flood-detection" className="lazy-page-slot">
              <Suspense fallback={<div className="page-loading">Loading Sentinel-1 flood study...</div>}>
                <CityFloodCheck
            key={selectedCity.name}
            city={selectedCity}
            api={api}
            current={current}
            weekRain={weekRain}
            weatherLoading={loading}
            weatherError={error}
            updatedAt={updatedAt}
            refresh={weatherRefresh}
          />
              </Suspense>
            </div>
          )}
          {activeNav === 'model-readiness' && (
            <div id="model-readiness" className="lazy-page-slot">
              <Suspense fallback={<div className="page-loading">Loading model readiness...</div>}>
                <OfficialAlerts />
<RiskDetails title="View river discharge forecast">
<RiverOutlook city={selectedCity} />
</RiskDetails>
<RecentEvaluation />
<RiskDetails title="View model inputs, training and technical details - live predictions disabled">
<ModelReadiness city={selectedCity} />
</RiskDetails>
              </Suspense>
            </div>
          )}
          {['history', 'reports', 'settings'].includes(activeNav) && (
            <div id={activeNav} className="lazy-page-slot">
              <Suspense fallback={<div className="page-loading">Loading account workspace...</div>}>
                <UserWorkspace page={activeNav} />
              </Suspense>
            </div>
          )}
        </div>
      <PageGuide page={activeNav} />
</main>
    </div>
  )
}


function App() {
  const [user, setUser] = useState(null)

  if (!user) {
    return (
      <main className="auth-entry">
        <div className="auth-entry-inner">
          <div className="auth-entry-brand">
            <Droplets size={36} />
            <h1>FloodGuard <span>AI</span></h1>
          </div>
          <p className="auth-entry-description">
            Sign in to your flood monitoring workspace.
          </p>
          <AuthWidget required onUserChange={setUser} />
        </div>
      </main>
    )
  }

  return (
    <Dashboard accountUser={user} onUserChange={setUser} />
  )
}

export default App

