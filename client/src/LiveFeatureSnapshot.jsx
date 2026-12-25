
import { useEffect, useState } from 'react'
import { RefreshCw, Satellite, AlertTriangle } from 'lucide-react'
import api from './data/api'
import './LiveFeatureSnapshot.css'

const fields = [
  ['rainfall_24h_mm', 'Rainfall (24 hours)', 'mm', 2],
  ['rainfall_72h_mm', 'Rainfall (72 hours)', 'mm', 2],
  ['elevation_m', 'Elevation', 'm', 1],
  ['slope_degrees', 'Terrain slope', 'degrees', 3],
  ['drainage_density', 'Drainage density proxy', 'km/km\u00B2', 4],
]

export default function LiveFeatureSnapshot({ city }) {
  const name = city?.name ?? 'Selected location'
  const lat = Number(city?.lat)
  const lon = Number(city?.lon)

  const [refresh, setRefresh] = useState(0)
  const [state, setState] = useState({
    loading: true,
    data: null,
    error: '',
  })

  const key = `${name}:${lat}:${lon}:${refresh}`


  const validLocation = Number.isFinite(lat) && Number.isFinite(lon)

  useEffect(() => {
    const controller = new AbortController()

    if (!validLocation) return () => controller.abort()

    api.get('/api/model/features', {
      params: { lat, lon, name },
      timeout: 360000,
      signal: controller.signal,
    }).then(({ data }) => {
      if (!controller.signal.aborted) {
        setState({ key, loading: false, data, error: '' })
      }
    }).catch((error) => {
      if (!controller.signal.aborted) {
        setState({
          key,
          loading: false,
          data: null,
          error: error.response?.data?.error
            || 'Current features could not be retrieved.',
        })
      }
    })

    return () => controller.abort()
  }, [key, lat, lon, name, validLocation])

  const loading = validLocation && (state.key !== key || state.loading)
  const data = validLocation && state.key === key ? state.data : null
  const error = !validLocation
    ? 'Select a valid city.'
    : state.key === key ? state.error : ''

  return (
    <article className="panel model-readiness-panel live-feature-panel">
      <div className="panel-header">
        <div>
          <p>SATELLITE AND TERRAIN DATA</p>
          <h2>Current model inputs - {name}</h2>
        </div>

        <button
          className="model-refresh-button"
          disabled={loading}
          onClick={() => setRefresh(value => value + 1)}
        >
          <RefreshCw size={16} /> Refresh data
        </button>
      </div>

      {loading && (
        <p className="live-feature-message">
          <Satellite size={18} />
          Retrieving NASA and Earth Engine features.
          This may take a few minutes.
        </p>
      )}

      {!loading && error && (
        <p className="live-feature-warning">
          <AlertTriangle size={18} />
          {error}
        </p>
      )}

      {!loading && data && (
        <>
          <div className="live-feature-grid">
            {fields.map(([field, label, unit, decimals]) => (
              <div className="live-feature-card" key={field}>
                <span>{label}</span>
                <strong>
                  {Number.isFinite(data.features?.[field])
                    ? data.features[field].toFixed(decimals)
                    : 'Unavailable'}
                </strong>
                <small>{unit}</small>
              </div>
            ))}
          </div>

          <div className="live-feature-details">
            <p>
              Rainfall coverage:
              {' '}{data.rainfall_coverage_percent}%
            </p>
            <p>
              Data age at retrieval:
              {' '}{data.rainfall_age_hours} hours
            </p>
            <p>
              Freshness:
              {' '}{data.freshness_check_passed
                ? 'Passed' : 'Stale or invalid'}
            </p>
            <p>
              Observation window end:
              {' '}{new Date(
                data.rainfall_window_end_utc
              ).toLocaleString('en-IN', {
                timeZone: 'Asia/Kolkata',
              })} IST
            </p>
            <p>
              Training version: {data.training_product_version}
              {' | '}
              Current version: {data.current_product_version}
            </p>
            
            <p>
              Reference coordinates:
              {' '}{data.location?.latitude},
              {' '}{data.location?.longitude}
            </p>
            <p>
              IMERG grid coordinates:
              {' '}{data.location?.grid_latitude},
              {' '}{data.location?.grid_longitude}
            </p>
            <p>Spatial scope: selected reference point, not entire district.</p>

          </div>

          {!data.reported_version_matches && (
            <p className="live-feature-warning">
              <AlertTriangle size={18} />
              Rainfall product version differs from training.
              Compatibility review is required.
            </p>
          )}

          <p className="live-feature-warning">
            Research inputs only. Flood-risk predictions
            remain disabled pending validation.
          </p>
        </>
      )}
    </article>
  )
}
