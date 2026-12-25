import { useEffect, useMemo, useState } from 'react'
import {
  AlertTriangle,
  CalendarDays,
  CheckCircle2,
  Clock3,
  Download,
  Layers,
  MapPinned,
  RefreshCw,
  Save,
  ScanLine,
  ShieldAlert,
} from 'lucide-react'
import {
  CircleMarker,
  GeoJSON,
  MapContainer,
  Polygon,
  Rectangle,
  TileLayer,
  Tooltip,
} from 'react-leaflet'
import api from './data/api'
import { CITIES } from './data/tamilNaduLocations'

function formatUtc(value) {
  if (!value) return 'Unavailable'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unavailable'
  return `${date.toLocaleString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    timeZone: 'UTC',
  })} UTC`
}

function FloodDetection({ selectedCity }) {
  const [chennaiMode, setChennaiMode] = useState('michaung-chennai')
  const city = CITIES.find((entry) => entry.name === selectedCity?.name)
  if (!city) return <section className="panel flood-detection-section"><p>Select a supported city to retrieve satellite acquisitions.</p></section>
  const studyId = city.name === 'Chennai' ? chennaiMode : city.id
  return (
    <FloodStudy
      key={studyId}
      city={city}
      studyId={studyId}
      onStudyChange={setChennaiMode}
    />
  )
}

// A new study mounts a new component; a delayed result from a previous city
// cannot update the map, exports, or saved-analysis state for the new city.
function FloodStudy({ city, studyId, onStudyChange }) {
  const [study, setStudy] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [beforeId, setBeforeId] = useState('')
  const [afterId, setAfterId] = useState('')
  const [comparePosition, setComparePosition] = useState(50)
  const [failedPreviewIds, setFailedPreviewIds] = useState([])
  const [analysis, setAnalysis] = useState(null)
  const [analysisLoading, setAnalysisLoading] = useState(false)
  const [analysisError, setAnalysisError] = useState('')
  const [extentGeojson, setExtentGeojson] = useState(null)
  const [extentVisible, setExtentVisible] = useState(true)
  const [extentOpacity, setExtentOpacity] = useState(55)
  const [saveMessage, setSaveMessage] = useState('')
  const [saving, setSaving] = useState(false)
  const historical = studyId === 'michaung-chennai'

  useEffect(() => {
    let cancelled = false

    async function fetchStudy() {
      setLoading(true)
      setError('')
      setStudy(null)
      setBeforeId('')
      setAfterId('')
      setAnalysis(null)
      setAnalysisError('')
      setExtentGeojson(null)
      setSaveMessage('')
      try {
        const response = await api.get('/api/flood-detection/study', {
          params: { study_id: studyId, ...(refresh ? { refresh: '1' } : {}) },
          timeout: 60000,
        })
        if (cancelled) return
        const nextStudy = response.data
        if (nextStudy.study_id !== studyId) {
          throw new Error('Catalogue location mismatch. No substitute data returned.')
        }
        setAnalysis(null)
        setAnalysisError('')
        setExtentGeojson(null)
        setStudy(nextStudy)
        setBeforeId(nextStudy.default_pair?.before_id ?? '')
        setAfterId(nextStudy.default_pair?.after_id ?? '')
        setFailedPreviewIds([])
      } catch (requestError) {
        if (!cancelled) {
          setStudy(null)
          setError(requestError?.response?.data?.error
            || (requestError?.response?.status
              ? `ASF acquisition catalog request failed (${requestError.response.status}).`
              : requestError?.message || 'Could not reach the ASF acquisition catalog.'))
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    fetchStudy()
    return () => {
      cancelled = true
    }
  }, [studyId, refresh])

  const clearAnalysis = () => {
    setAnalysis(null)
    setAnalysisError('')
    setExtentGeojson(null)
    setSaveMessage('')
  }

  const acquisitions = useMemo(() => study?.acquisitions ?? [], [study])
  const eventDate = study?.event_date ?? ''
  const beforeScene = acquisitions.find((scene) => scene.id === beforeId)
  const afterScene = acquisitions.find((scene) => scene.id === afterId)
  const beforeScenes = useMemo(
    () => acquisitions.filter((scene) => historical
      ? scene.acquisition_date < eventDate
      : afterScene && Date.parse(scene.acquired_at) < Date.parse(afterScene.acquired_at)),
    [acquisitions, eventDate, historical, afterScene],
  )
  const afterScenes = useMemo(
    () => acquisitions.filter((scene) => historical
      ? scene.acquisition_date > eventDate
      : beforeScene && Date.parse(scene.acquired_at) > Date.parse(beforeScene.acquired_at)),
    [acquisitions, eventDate, historical, beforeScene],
  )
  const pairReady = Boolean(beforeScene && afterScene
    && Date.parse(beforeScene.acquired_at) < Date.parse(afterScene.acquired_at))
  const gapDays = pairReady
    ? (Date.parse(afterScene.acquired_at) - Date.parse(beforeScene.acquired_at)) / 86400000
    : null
  const daysAfterEvent = historical && afterScene
    ? Math.floor(
      (Date.parse(afterScene.acquired_at) - Date.parse(`${eventDate}T00:00:00Z`))
      / 86400000,
    )
    : null
  const previewsReady = Boolean(
    beforeScene?.browse_url
      && afterScene?.browse_url
      && !failedPreviewIds.includes(beforeId)
      && !failedPreviewIds.includes(afterId),
  )

  function markPreviewFailed(sceneId) {
    setFailedPreviewIds((current) => (
      current.includes(sceneId) ? current : [...current, sceneId]
    ))
  }

  async function runAnalysis() {
    if (!pairReady || analysisLoading || loading) return
    setAnalysisLoading(true)
    setAnalysisError('')
    setAnalysis(null)
    setExtentGeojson(null)
    setSaveMessage('')
    try {
      const response = await api.get('/api/flood-detection/analysis', {
        params: { study_id: studyId, before_id: beforeId, after_id: afterId },
        timeout: 300000,
      })
      if (response.data.study_id !== studyId
        || response.data.before?.product_id !== beforeId
        || response.data.after?.product_id !== afterId) {
        throw new Error('Analysis location or acquisition mismatch.')
      }
      const extentResponse = await api.get(response.data.extent_geojson_url, {
        timeout: 60000,
      })
      setAnalysis(response.data)
      setExtentGeojson(extentResponse.data)
    } catch (requestError) {
      setAnalysisError(requestError?.response?.data?.error
        || (requestError?.response?.status
          ? `Sentinel-1 analysis request failed (${requestError.response.status}).`
          : requestError?.message || 'Could not reach the Sentinel-1 analysis service.'))
    } finally {
      setAnalysisLoading(false)
    }
  }

  function downloadFloodCsv() {
    if (!analysis) return
    const rows = [
      ['property', 'value'],
      ['study_id', studyId],
      ['city', city.name],
      ['comparison_mode', analysis.comparison_mode],
      ['result_type', analysis.result_type],
      ['before_acquired_at', analysis.before.acquired_at],
      ['after_acquired_at', analysis.after.acquired_at],
      ['retrieved_at', analysis.retrieved_at],
      ['processed_at', analysis.processed_at],
      ['product_name', analysis.product_name],
      ['data_source', analysis.data_source],
      ['polarization', analysis.polarization],
      ['spatial_resolution_m', analysis.spatial_resolution_m.join(' x ')],
      ['threshold_db', analysis.threshold_db],
      ['candidate_area_hectares', analysis.candidate_area_hectares],
      ['candidate_area_square_kilometres', analysis.candidate_area_square_kilometres],
      ['valid_coverage_fraction', analysis.valid_coverage_fraction],
      ['qualification', analysis.qualification],
    ]
    const csv = rows.map((row) => row.map((value) => `"${String(value ?? '').replaceAll('"', '""')}"`).join(',')).join('\r\n')
    const url = URL.createObjectURL(new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' }))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `floodguard-${studyId}-change-candidates.csv`
    anchor.hidden = true
    document.body.append(anchor)
    anchor.click()
    anchor.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  function downloadFloodGeojson() {
    if (!extentGeojson) return
    const url = URL.createObjectURL(new Blob(
      [JSON.stringify(extentGeojson, null, 2)],
      { type: 'application/geo+json;charset=utf-8' },
    ))
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `floodguard-${studyId}-change-candidates.geojson`
    anchor.hidden = true
    document.body.append(anchor)
    anchor.click()
    anchor.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  async function saveFloodAnalysis() {
    if (!analysis || !extentGeojson || saving) return
    setSaving(true)
    setSaveMessage('')
    try {
      await api.post('/api/user/records', {
        kind: 'flood_analysis',
        title: `${city.name} · Sentinel-1 ${historical ? 'historical study' : 'recent comparison'} · ${analysis.after.acquired_at.slice(0, 10)}`,
        payload: { analysis, extent_geojson: extentGeojson },
      }, { timeout: 30000 })
      setSaveMessage('Radar analysis saved to your account.')
    } catch (requestError) {
      setSaveMessage(requestError?.response?.data?.error || 'Sign in to save this analysis to your account.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="flood-detection-section panel">
      <div className="panel-header flood-heading">
        <div><p>SENTINEL-1 SAR · {historical ? 'HISTORICAL STUDY' : 'RECENT COMPARISON'}</p><h2>Flood detection - {city.name}</h2></div>
        <div className="flood-header-status">
          {loading
            ? <><RefreshCw size={14} className="spin" /> Discovering acquisitions</>
            : error
              ? <><AlertTriangle size={14} /> Catalog unavailable</>
              : study?.default_pair
                ? <><CheckCircle2 size={14} /> Compatible catalogue pair</>
                : <><AlertTriangle size={14} /> No compatible pair</>}
        </div>
      </div>

      <div className="flood-controls">
        <label className="flood-control">
          <MapPinned size={15} />
          <span>Study area</span>
          <select
            value={studyId}
            disabled={city.name !== 'Chennai' || loading || analysisLoading || saving}
            onChange={(event) => onStudyChange(event.target.value)}
          >
            {city.name === 'Chennai' && (
              <option value="michaung-chennai">Chennai · Cyclone Michaung (historical)</option>
            )}
            <option value={city.id}>{city.name} · Recent radar comparison</option>
          </select>
        </label>
        <button
          className="sat-refresh-button"
          onClick={() => setRefresh((count) => count + 1)}
          disabled={loading || analysisLoading || saving}
          aria-label="Refresh Sentinel-1 acquisition metadata"
        >
          <RefreshCw size={15} /> Refresh catalog
        </button>
      </div>

      {error && <div className="error-banner flood-error"><AlertTriangle size={17} />{error}</div>}

      {loading && (
        <div className="flood-location-unavailable">
          <RefreshCw size={17} className="spin" /> Retrieving acquisitions for {city.name}...
        </div>
      )}

      {study && !study.default_pair && (
        <div className="flood-location-unavailable">
          <AlertTriangle size={17} />
          <p>No compatible pair was found in the returned records for {city.name}. No substitute images or change area will be shown.</p>
        </div>
      )}

      {study?.catalog_limit_reached && (
        <div className="flood-location-unavailable">
          <AlertTriangle size={17} /> Catalogue result limit reached; additional acquisitions may exist.
        </div>
      )}

      {!error && study && (
        <>
          <div className="flood-study-alert">
            <ShieldAlert size={18} />
            <div>
              <strong>Radar change candidates are not a confirmed flood map</strong>
              <p>
                Analysis uses authenticated, georeferenced OPERA RTC-S1 VH rasters, not the
                browse images. The overlay marks experimental land-to-low-backscatter changes;
                it is not a validated flood extent. {historical
                  ? ` The selected post-event pass is ${daysAfterEvent ?? '—'} days after the reported event date.`
                  : ' Recent acquisitions are compared without assigning a flood event or onset date.'}
              </p>
            </div>
          </div>

          <div className="flood-layout">
            <article className="flood-map-panel">
              <div className="flood-subheader">
                <div><p>GEOGRAPHICAL VIEW</p><h3>{study.study_area.name}</h3></div>
                <span>OpenStreetMap</span>
              </div>
              <div className="flood-map-wrap">
                <MapContainer
                  key={study.study_id}
                  center={[
                    study.study_area.center.latitude,
                    study.study_area.center.longitude,
                  ]}
                  zoom={historical ? 9 : 10}
                  minZoom={7}
                  maxZoom={13}
                  scrollWheelZoom
                  className="flood-map"
                >
                  <TileLayer
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                  />
                  <Rectangle
                    bounds={[
                      [study.study_area.bounds.south, study.study_area.bounds.west],
                      [study.study_area.bounds.north, study.study_area.bounds.east],
                    ]}
                    pathOptions={{
                      color: '#67e8f9',
                      fillColor: '#0891b2',
                      fillOpacity: 0.08,
                      weight: 2,
                      dashArray: '6 5',
                    }}
                  />
                  {beforeScene?.footprint_latlon && (
                    <Polygon
                      positions={beforeScene.footprint_latlon}
                      pathOptions={{
                        color: '#a78bfa',
                        fillColor: '#8b5cf6',
                        fillOpacity: 0.035,
                        weight: 1.5,
                      }}
                    />
                  )}
                  {afterScene?.footprint_latlon && (
                    <Polygon
                      positions={afterScene.footprint_latlon}
                      pathOptions={{
                        color: '#67e8f9',
                        fillColor: '#0891b2',
                        fillOpacity: 0.035,
                        weight: 1.5,
                      }}
                    />
                  )}
                  {extentVisible && extentGeojson && (
                    <GeoJSON
                      key={`${beforeId}-${afterId}`}
                      data={extentGeojson}
                      style={{
                        color: '#fb7185',
                        fillColor: '#f43f5e',
                        fillOpacity: (extentOpacity / 100) * 0.6,
                        weight: 1,
                      }}
                    />
                  )}
                  <CircleMarker
                    center={[
                      study.study_area.center.latitude,
                      study.study_area.center.longitude,
                    ]}
                    radius={5}
                    pathOptions={{
                      color: '#f0abfc',
                      fillColor: '#c026d3',
                      fillOpacity: 0.9,
                      weight: 2,
                    }}
                  >
                    <Tooltip>{city.name} reference point</Tooltip>
                  </CircleMarker>
                </MapContainer>
                <div className="flood-map-label">
                  <span>CATALOG SEARCH WINDOW</span>
                  <strong>
                    {study.study_area.bounds.south.toFixed(2)}°–{study.study_area.bounds.north.toFixed(2)}° N · {study.study_area.bounds.west.toFixed(2)}°–{study.study_area.bounds.east.toFixed(2)}° E
                  </strong>
                </div>
              </div>
              <div className="flood-map-legend">
                <span className="study-boundary-key" /> Catalog search window
                <span className="scene-footprint-key" /> Selected RTC scene footprints
                {extentGeojson && extentVisible && (
                  <><span className="flood-candidate-key" /> Experimental change candidates</>
                )}
                <span className="chennai-point-key" /> {city.name} reference point
              </div>
            </article>

            <article className="flood-comparison-panel">
              <div className="flood-subheader">
                <div><p>RTC BROWSE IMAGES</p><h3>Before / after comparison</h3></div>
                <ScanLine size={17} />
              </div>
              <div className="flood-date-controls">
                <label>
                  <CalendarDays size={14} />
                  <span>Before</span>
                  <select
                    value={beforeId}
                    onChange={(event) => {
                      clearAnalysis()
                      setBeforeId(event.target.value)
                      setFailedPreviewIds([])
                    }}
                    disabled={!beforeScenes.length || analysisLoading || saving}
                    aria-label="Select earlier Sentinel-1 acquisition"
                  >
                    {beforeScenes.map((scene) => (
                      <option key={scene.id} value={scene.id}>
                        {scene.acquisition_date} · {scene.tile}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  <CalendarDays size={14} />
                  <span>After</span>
                  <select
                    value={afterId}
                    onChange={(event) => {
                      clearAnalysis()
                      setAfterId(event.target.value)
                      setFailedPreviewIds([])
                    }}
                    disabled={!afterScenes.length || analysisLoading || saving}
                    aria-label="Select later Sentinel-1 acquisition"
                  >
                    {afterScenes.map((scene) => (
                      <option key={scene.id} value={scene.id}>
                        {scene.acquisition_date} · {scene.tile}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {previewsReady ? (
                <div className="flood-compare-wrap">
                  <div className="flood-compare-image">
                    <img
                      className="flood-compare-before"
                      src={beforeScene.browse_url}
                      alt={`ASF Sentinel-1 RTC browse preview, earlier acquisition ${beforeScene.acquisition_date}`}
                      onError={() => markPreviewFailed(beforeId)}
                    />
                    <div
                      className="flood-compare-after"
                      style={{ clipPath: `inset(0 0 0 ${comparePosition}%)` }}
                    >
                      <img
                        src={afterScene.browse_url}
                        alt={`ASF Sentinel-1 RTC browse preview, later acquisition ${afterScene.acquisition_date}`}
                        onError={() => markPreviewFailed(afterId)}
                      />
                    </div>
                    <div className="flood-compare-divider" style={{ left: `${comparePosition}%` }} />
                    <span className="flood-image-label before">BEFORE · {beforeScene.acquisition_date}</span>
                    <span className="flood-image-label after">AFTER · {afterScene.acquisition_date}</span>
                  </div>
                  <label className="flood-compare-slider">
                    <span>Before</span>
                    <input
                      type="range"
                      min="0"
                      max="100"
                      value={comparePosition}
                      onChange={(event) => setComparePosition(Number(event.target.value))}
                      aria-label="Compare earlier and later radar browse previews"
                    />
                    <span>After</span>
                  </label>
                </div>
              ) : (
                <div className="flood-preview-unavailable">
                  {loading
                    ? <><RefreshCw size={17} className="spin" /> Loading acquisition previews...</>
                    : <><AlertTriangle size={17} /> ASF browse preview is unavailable for the selected acquisition. No substitute imagery is shown.</>}
                </div>
              )}
              <p className="flood-preview-caption">
                <Layers size={13} />
                ASF browse PNGs are display-only; the derived GeoJSON overlay comes from numerical VH rasters.
              </p>
            </article>
          </div>

          <div className="flood-metadata-grid">
            {[['Before acquisition', beforeScene], ['After acquisition', afterScene]].map(([label, scene]) => (
              <article className="flood-metadata-card" key={label}>
                <div className="flood-metadata-title"><Clock3 size={15} /><strong>{label}</strong></div>
                {scene ? (
                  <>
                    <p>{formatUtc(scene.acquired_at)}</p>
                    <dl>
                      <div><dt>Platform / orbit</dt><dd>{scene.platform} · {scene.orbit_direction}</dd></div>
                      <div><dt>Relative orbit / tile</dt><dd>{scene.relative_orbit ?? 'Unavailable'} · {scene.tile}</dd></div>
                      <div><dt>Polarization</dt><dd>{scene.polarizations.join(', ') || 'Unavailable'}</dd></div>
                      <div><dt>Product processing</dt><dd>{formatUtc(scene.processing_date)}</dd></div>
                      <div><dt>Product</dt><dd className="flood-product-id">{scene.id}</dd></div>
                    </dl>
                  </>
                ) : <p className="flood-unavailable-text">No compatible catalog acquisition selected.</p>}
              </article>
            ))}
            <article className="flood-area-card">
              <div className="flood-metadata-title"><ShieldAlert size={15} /><strong>Potential change-candidate area</strong></div>
              <div className="flood-area-values">
                <span>{analysis ? Number(analysis.candidate_area_hectares).toLocaleString('en-IN', { maximumFractionDigits: 2 }) : 'Unavailable'} <small>ha</small></span>
                <span>{analysis ? Number(analysis.candidate_area_square_kilometres).toLocaleString('en-IN', { maximumFractionDigits: 3 }) : 'Unavailable'} <small>km²</small></span>
              </div>
              <p>
                {analysis
                  ? `${analysis.candidate_pixel_count.toLocaleString('en-IN')} changed pixels; not a confirmed flood area.`
                  : 'Run raster analysis to calculate a data-backed candidate area.'}
              </p>
            </article>
            <article className="flood-metadata-card">
              <div className="flood-metadata-title"><Layers size={15} /><strong>Raster analysis details</strong></div>
              {analysis ? (
                <dl className="flood-analysis-details">
                  <div><dt>Method / threshold</dt><dd>Otsu · {analysis.threshold_db} dB</dd></div>
                  <div><dt>Valid study-area coverage</dt><dd>{(analysis.valid_coverage_fraction * 100).toFixed(1)}%</dd></div>
                  <div><dt>Resolution / CRS</dt><dd>{analysis.spatial_resolution_m.join(' x ')} m · {analysis.crs}</dd></div>
                  <div><dt>Raster retrieved</dt><dd>{formatUtc(analysis.retrieved_at)}</dd></div>
                  <div><dt>Analysis processed</dt><dd>{formatUtc(analysis.processed_at)}</dd></div>
                </dl>
              ) : (
                <p className="flood-unavailable-text">
                  No classification is shown until numerical raster retrieval and validation succeed.
                </p>
              )}
            </article>
          </div>

          <div className="flood-layer-controls">
            <label>
              <input
                type="checkbox"
                checked={extentVisible}
                disabled={!extentGeojson}
                onChange={(event) => setExtentVisible(event.target.checked)}
                aria-label="Show experimental radar change-candidate overlay"
              />
              <span>Experimental change-candidate overlay</span>
              <small>{extentGeojson ? 'Derived from VH rasters; not a confirmed flood extent' : 'Unavailable until analysis completes'}</small>
            </label>
            <label className="flood-overlay-opacity">
              <span>Overlay opacity</span>
              <input
                type="range"
                min="0"
                max="100"
                value={extentOpacity}
                disabled={!extentGeojson}
                onChange={(event) => setExtentOpacity(Number(event.target.value))}
                aria-label="Radar change-candidate overlay opacity"
              />
              <strong>{extentGeojson ? `${extentOpacity}%` : 'Unavailable'}</strong>
            </label>
            <div className="flood-processing-status">
              <span className={`flood-status-dot${analysis ? ' complete' : analysisError ? ' error' : ''}`} />
              <div>
                <strong>
                  Processing status: {analysisLoading ? 'running' : analysis ? 'complete · experimental' : analysisError ? 'failed' : 'not run'}
                </strong>
                <small>
                  {analysisLoading
                    ? 'Retrieving and comparing the selected authenticated VH rasters.'
                    : analysisError
                      ? analysisError
                      : analysis
                        ? `${analysis.valid_overlap_pixel_count.toLocaleString('en-IN')} valid overlapping pixels; ${analysis.missing_or_unobserved_pixel_count.toLocaleString('en-IN')} pixels missing or outside the shared swath.`
                        : 'The backend validates product metadata, grid alignment, units, and no-data before classification.'}
                </small>
              </div>
            </div>
            <button
              className="sat-refresh-button flood-analyze-button"
              onClick={runAnalysis}
              disabled={!pairReady || analysisLoading || loading || saving}
            >
              {analysisLoading
                ? <><RefreshCw size={14} className="spin" /> Analyzing</>
                : <><ScanLine size={14} /> Run raster analysis</>}
            </button>
          </div>

          {analysis && (
            <div className="flood-export-actions">
              <button type="button" className="sat-refresh-button" onClick={downloadFloodGeojson} disabled={!extentGeojson}>
                <Download size={14} /> Export GeoJSON
              </button>
              <button type="button" className="sat-refresh-button" onClick={downloadFloodCsv}>
                <Download size={14} /> Export CSV
              </button>
              <button type="button" className="sat-refresh-button" onClick={saveFloodAnalysis} disabled={saving || !extentGeojson}>
                <Save size={14} /> {saving ? 'Saving...' : 'Save analysis'}
              </button>
              {saveMessage && <span role="status">{saveMessage}</span>}
            </div>
          )}

          <div className="flood-temporal-caveat">
            <AlertTriangle size={16} />
            <p>
              {historical
                ? `The selected post-event pass is ${daysAfterEvent ?? '—'} days after the reported 5 Dec 2023 landfall. It cannot establish peak flood extent from that event.`
                : `Recent comparison interval: ${gapDays === null ? 'unavailable' : gapDays.toFixed(1) + ' days'}. No flood event is assigned. The search box is around a reference location, not a city or district boundary.`}
              {' '}The reported area is limited to pixels valid in both scenes and must not be interpreted as confirmed flood area.
            </p>
          </div>

          <div className="flood-attribution">
            <span>Data: <a href="https://asf.alaska.edu/" target="_blank" rel="noreferrer">NASA OPERA / ASF DAAC</a></span>
            <span>Basemap: <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a></span>
            <span>Date-stamped Sentinel-1 observations · not live monitoring</span>
          </div>
        </>
      )}
    </section>
  )
}

export default FloodDetection
