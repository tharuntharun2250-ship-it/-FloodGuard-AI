
import { useEffect, useMemo, useState } from 'react'
import {
  MapContainer,
  TileLayer,
  CircleMarker,
  GeoJSON,
  Tooltip,
  useMap
} from 'react-leaflet'
import {
  RefreshCw,
  AlertTriangle,
  MapPinned,
  Layers,
  Maximize2
} from 'lucide-react'
import L from 'leaflet'
import api from './data/api'
import { CITIES } from './data/tamilNaduLocations'
import './RegionalFloodMap.css'

function CameraController({ camera, selectedCity, overlay }) {
  const map = useMap()

  useEffect(() => {
    const observer = typeof ResizeObserver !== 'undefined'
      ? new ResizeObserver(() => map.invalidateSize({ pan: false }))
      : null

    observer?.observe(map.getContainer())

    return () => observer?.disconnect()
  }, [map])

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      map.invalidateSize({ pan: false })

      if (camera.mode === 'city') {
        map.setView([selectedCity.lat, selectedCity.lon], 10)
      } else if (camera.mode === 'overlay' && overlay) {
        const bounds = L.geoJSON(overlay).getBounds()

        if (bounds.isValid()) {
          map.fitBounds(bounds, {
            padding: [35, 35],
            maxZoom: 12
          })
        }
      } else {
        map.fitBounds(
          CITIES.map(city => [city.lat, city.lon]),
          {
            padding: [35, 35],
            maxZoom: 8
          }
        )
      }
    })

    return () => cancelAnimationFrame(frame)
  }, [map, camera, selectedCity.lat, selectedCity.lon, overlay])

  return null
}

function validCoordinates(value) {
  if (!Array.isArray(value) || value.length === 0) {
    return false
  }

  if (typeof value[0] === 'number') {
    return value.length >= 2
      && Number.isFinite(value[0])
      && Number.isFinite(value[1])
      && Math.abs(value[0]) <= 180
      && Math.abs(value[1]) <= 90
  }

  return value.every(validCoordinates)
}

function readSavedAnalysis(record) {
  const analysis = record?.payload?.analysis
  const geojson = record?.payload?.extent_geojson

  if (
    analysis?.status !== 'complete'
    || analysis.result_type !== 'experimental_land_to_low_backscatter_candidates'
    || geojson?.type !== 'FeatureCollection'
    || !Array.isArray(geojson.features)
  ) {
    return null
  }

  const valid = geojson.features.every(feature => (
    feature?.type === 'Feature'
    && ['Polygon', 'MultiPolygon'].includes(feature.geometry?.type)
    && validCoordinates(feature.geometry.coordinates)
    && feature.properties?.classification === 'potential_land_to_low_backscatter_change'
  ))

  if (!valid) return null

  if (
    analysis.study_id
    && analysis.study_id !== 'michaung-chennai'
    && geojson.features.some(feature =>
      feature.properties?.study_id !== analysis.study_id
    )
  ) {
    return null
  }

  const legacyChennaiPair = !analysis.study_id
    && analysis.before?.product_id?.includes('T092-196460-IW1')
    && analysis.after?.product_id?.includes('T092-196460-IW1')
    && analysis.before?.acquired_at?.startsWith('2023-11-30')
    && analysis.after?.acquired_at?.startsWith('2024-01-17')

  const city = analysis.city
    || (legacyChennaiPair ? 'Chennai (legacy study)' : 'Location not recorded')

  const cityId = analysis.study_id === 'michaung-chennai'
    || legacyChennaiPair
    ? 'city-chennai'
    : analysis.study_id

  return {
    key: [
      analysis.study_id || 'legacy',
      analysis.before?.product_id,
      analysis.after?.product_id,
      analysis.processed_at
    ].join('|'),
    city,
    cityId,
    analysis,
    geojson
  }
}

export default function RegionalFloodMap({
  selectedCity,
  setSelectedCity
}) {

  const [records, setRecords] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [selectedKey, setSelectedKey] = useState('auto')
  const [camera, setCamera] = useState({
    mode: 'all',
    sequence: 0
  })

  useEffect(() => {
    const controller = new AbortController()

    async function loadRecords() {
      setLoading(true)
      setError('')
      setRecords([])

      try {
        const response = await api.get('/api/user/records', {
          params: { kind: 'flood_analysis' },
          timeout: 30000,
          signal: controller.signal
        })

        if (!Array.isArray(response.data.records)) {
          throw new Error('Unexpected saved-analysis response.')
        }

        const unique = new Map()

        response.data.records
          .map(readSavedAnalysis)
          .filter(Boolean)
          .forEach(record => unique.set(record.key, record))

        const results = [...unique.values()].sort(
          (a, b) => (
            Date.parse(b.analysis.processed_at || 0) || 0
          ) - (
            Date.parse(a.analysis.processed_at || 0) || 0
          )
        )

        if (!controller.signal.aborted) {
          setRecords(results)
        }

      } catch (requestError) {
        if (!controller.signal.aborted) {
          setError(
            requestError?.response?.data?.error
            || 'Could not retrieve your saved radar analyses.'
          )
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }

    loadRecords()

    return () => controller.abort()

  }, [refresh])

  const selected = useMemo(() => {

    if (selectedKey === 'none') return null

    if (selectedKey === 'auto') {
      const cityId = CITIES.find(
        city => city.name === selectedCity.name
      )?.id

      return records.find(
        record => record.cityId === cityId
      ) || null
    }

    return records.find(
      record => record.key === selectedKey
    ) || null

  }, [records, selectedKey, selectedCity.name])

  const overlay = selected?.geojson || null

  const moveCamera = mode => {
    setCamera(current => ({
      mode,
      sequence: current.sequence + 1
    }))
  }

  return (
    <article className="panel map-panel regional-flood-map" id="map">

      <div className="panel-header">
        <div>
          <p>GEOGRAPHICAL VIEW</p>
          <h2>Tamil Nadu Flood Monitoring Map</h2>
        </div>
      </div>

      <div className="regional-map-controls">

        <button
          className="regional-map-button"
          onClick={() => moveCamera('all')}
        >
          <Maximize2 size={16} />
          Fit all cities
        </button>

        <button
          className="regional-map-button"
          onClick={() => moveCamera('city')}
        >
          <MapPinned size={16} />
          Selected city
        </button>

        <button
          className="regional-map-button"
          disabled={!overlay?.features?.length}
          onClick={() => moveCamera('overlay')}
        >
          <Layers size={16} />
          Fit radar overlay
        </button>

        <button
          className="regional-map-button"
          disabled={loading}
          onClick={() => setRefresh(value => value + 1)}
        >
          <RefreshCw size={16} />
          Refresh analyses
        </button>

      </div>

      <div className="regional-analysis-selector">

        <label htmlFor="saved-radar-analysis">
          Saved radar analysis
        </label>

        <select
          id="saved-radar-analysis"
          value={selectedKey}
          onChange={event => setSelectedKey(event.target.value)}
        >
          <option value="auto">
            Latest saved analysis for selected city
          </option>

          <option value="none">
            City locations only
          </option>

          {records.map(record => (
            <option key={record.key} value={record.key}>
              {record.city} - {record.analysis.after?.acquired_at?.slice(0, 10)}
            </option>
          ))}

        </select>

      </div>

      <div className="map-wrap regional-map-wrap">

        <MapContainer
          center={[10.8,78.7]}
          zoom={7}
          minZoom={5}
          maxZoom={13}
          scrollWheelZoom
          className="leaflet-map"
        >

          <TileLayer
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />

          <CameraController
            camera={camera}
            selectedCity={selectedCity}
            overlay={overlay}
          />

          {overlay && (
            <GeoJSON
              key={selected.key}
              data={overlay}
              style={{
                color: '#fb7185',
                fillColor: '#f43f5e',
                fillOpacity: 0.48,
                weight: 1
              }}
            />
          )}

          {CITIES.map(city => (
            <CircleMarker
              key={city.name}
              center={[city.lat,city.lon]}
              radius={selectedCity.name === city.name ? 9 : 6}
              pathOptions={{
                color: '#67e8f9',
                fillColor: '#0891b2',
                fillOpacity: 0.85,
                weight: 2
              }}
              eventHandlers={{
                click: () => {
                  setSelectedCity(city)
                  setSelectedKey('auto')
                }
              }}
            >
              <Tooltip>{city.name}</Tooltip>
            </CircleMarker>
          ))}

        </MapContainer>

      </div>

      <div className="regional-map-legend">
        <span>
          <i className="location-swatch" />
          Monitoring locations
        </span>
        <span>
          <i className="candidate-swatch" />
          Experimental radar change candidates
        </span>
      </div>

      <div className="regional-map-summary">

        <div>
          <span>Monitoring locations</span>
          <strong>{CITIES.length}</strong>
        </div>

        <div>
          <span>Saved analyses</span>
          <strong>{loading || error ? 'Unavailable' : records.length}</strong>
        </div>

        <div>
          <span>Selected city</span>
          <strong>{selectedCity.name}</strong>
        </div>

        <div>
          <span>Change-candidate area</span>
          <strong>
            {selected && Number.isFinite(selected.analysis.candidate_area_square_kilometres)
              ? selected.analysis.candidate_area_square_kilometres.toFixed(3) + ' km2'
              : 'Unavailable'}
          </strong>
        </div>

      </div>

      {loading && (
        <div className="regional-map-notice">
          Retrieving saved radar analyses...
        </div>
      )}

      {error && (
        <div className="regional-map-notice">
          <AlertTriangle size={16} /> {error}
        </div>
      )}

      {!loading && !error && !selected && (
        <div className="regional-map-notice">
          No saved radar overlay selected or available for this location.
          Run and save an analysis in Flood Detection, then refresh analyses
          here. Missing observations are not an all-clear.
        </div>
      )}

      {selected && (
        <div className="regional-map-notice">
          <strong>Overlay: {selected.city}</strong>
          <p>
            Earlier acquisition: {selected.analysis.before?.acquired_at || 'Unavailable'}
          </p>
          <p>
            Later acquisition: {selected.analysis.after?.acquired_at || 'Unavailable'}
          </p>
          <p>
            Valid study-area coverage: {
              Number.isFinite(selected.analysis.valid_coverage_fraction)
                ? (selected.analysis.valid_coverage_fraction * 100).toFixed(1) + '%'
                : 'Unavailable'
            }
          </p>
          <p>
            {selected.analysis.qualification}
          </p>
        </div>
      )}

      <div className="regional-map-disclaimer">
        Red overlays are saved experimental satellite radar changes,
        not confirmed flood boundaries, live flood predictions or
        official disaster warnings.
      </div>

    </article>
  )
}
