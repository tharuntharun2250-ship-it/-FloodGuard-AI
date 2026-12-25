import { useEffect, useState } from 'react'
import axios from 'axios'
import './SatelliteImagery.css'
import {
  AlertTriangle,
  CalendarDays,
  Layers,
  RefreshCw,
} from 'lucide-react'
import { CircleMarker, MapContainer, TileLayer, Tooltip, useMap } from 'react-leaflet'
import { CITIES } from './data/tamilNaduLocations'

const NASA_WMTS = 'https://gibs.earthdata.nasa.gov/wmts/epsg3857/best'
const SATELLITE_LAYERS = [
  {
    "id": "VIIRS_NOAA20_CorrectedReflectance_TrueColor",
    "name": "VIIRS NOAA-20 - True color",
    "matrix": "GoogleMapsCompatible_Level9",
    "maxZoom": 9,
    "format": "jpg",
    "temporalResolution": "daily",
    "attribution": "NASA GIBS / NOAA-20 VIIRS"
  },
  {
    "id": "VIIRS_NOAA21_CorrectedReflectance_TrueColor",
    "name": "VIIRS NOAA-21 - True color",
    "matrix": "GoogleMapsCompatible_Level9",
    "maxZoom": 9,
    "format": "jpg",
    "temporalResolution": "daily",
    "attribution": "NASA GIBS / NOAA-21 VIIRS"
  }
,
  {
    id: 'MODIS_Terra_CorrectedReflectance_TrueColor',
    name: 'MODIS Terra - True color (archive)',
    matrix: 'GoogleMapsCompatible_Level9',
    maxZoom: 9,
    format: 'jpg',
    temporalResolution: 'daily',
    attribution: 'NASA GIBS / MODIS Terra',
  },
  {
    id: 'MODIS_Terra_Cloud_Fraction_Day',
    name: 'MODIS Terra - Cloud fraction (archive)',
    matrix: 'GoogleMapsCompatible_Level6',
    maxZoom: 6,
    format: 'png',
    temporalResolution: 'daily',
    type: 'observation',
    legend: 'https://gibs.earthdata.nasa.gov/legends/MODIS_Cloud_Fraction_H.svg',
    attribution: 'NASA GIBS / MODIS Terra',
  },
  {
    id: 'IMERG_Precipitation_Rate_30min',
    name: 'GPM IMERG · Precipitation rate',
    matrix: 'GoogleMapsCompatible_Level6',
    maxZoom: 6,
    format: 'png',
    temporalResolution: '30-minute',
    type: 'observation',
    legend: 'https://gibs.earthdata.nasa.gov/legends/GPM_Precipitation_Rate_H.svg',
    attribution: 'NASA GIBS / GPM IMERG',
  },
]


function getLayerDomain(domainText) {

  const ranges = domainText.split(',').map(value => {

    const [start, finish, period] = value.trim().split('/')

    return {
      start,
      end: finish || start,
      period
    }

  }).filter(range =>
    Number.isFinite(Date.parse(range.start)) &&
    Number.isFinite(Date.parse(range.end))
  ).sort((a, b) => Date.parse(a.start) - Date.parse(b.start))

  const latestRange = ranges.reduce(
    (latest, current) => (
      !latest || Date.parse(current.end) > Date.parse(latest.end)
        ? current : latest
    ),
    null
  )

  return {
    ranges,
    earliest: ranges[0]?.start,
    latest: latestRange?.end
  }
}

function durationInMilliseconds(period) {
  const match = period?.match(/^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$/)
  if (!match) return period === 'P1D' ? 86400000 : null
  return ((Number(match[1]) || 0) * 3600 + (Number(match[2]) || 0) * 60 + (Number(match[3]) || 0)) * 1000
}

function availableTimeForDate(domain, date, isTimed) {
  const dayStart = Date.parse(`${date}T00:00:00Z`)
  const dayEnd = dayStart + 86400000 - 1
  let latest = null

  for (const range of domain?.ranges ?? []) {
    const start = Date.parse(range.start)
    const end = Date.parse(range.end)
    if (!Number.isFinite(start) || !Number.isFinite(end) || end < dayStart || start > dayEnd) continue

    if (!range.period) {
      if (range.start.slice(0, 10) === date) latest = range.start
      continue
    }

    const step = durationInMilliseconds(range.period)
    if (!step) continue
    const lastOnDate = Math.min(end, dayEnd)
    const time = start + Math.floor((lastOnDate - start) / step) * step
    if (time >= Math.max(start, dayStart) && (!latest || time > Date.parse(latest))) {
      latest = isTimed ? new Date(time).toISOString().replace('.000Z', 'Z') : new Date(time).toISOString().slice(0, 10)
    }
  }

  return latest
}


function recommendedDate(domain, layer) {

  const latest = domain?.latest?.slice(0, 10) || ''

  if (!latest) return ''

  const today = new Date().toISOString().slice(0, 10)

  if (layer.id.startsWith('VIIRS_NOAA') && latest >= today) {

    const yesterday = new Date(
      Date.parse(today + 'T00:00:00Z') - 86400000
    ).toISOString().slice(0, 10)

    if (availableTimeForDate(domain, yesterday, false)) {
      return yesterday
    }
  }

  if (layer.id.startsWith('MODIS_Terra') && latest > '2026-12-01') {
    if (availableTimeForDate(domain, '2026-12-01', false)) {
      return '2026-12-01'
    }
  }

  return latest
}

function containsVisibleImage(tile) {

  try {
    const canvas = document.createElement('canvas')

    canvas.width = 32
    canvas.height = 32

    const context = canvas.getContext('2d')

    context.drawImage(tile, 0, 0, 32, 32)

    const pixels = context.getImageData(0, 0, 32, 32).data

    for (let i = 0; i < pixels.length; i += 4) {
      if (
        pixels[i + 3] > 0 &&
        Math.max(pixels[i], pixels[i + 1], pixels[i + 2]) > 8
      ) {
        return true
      }
    }

    return false

  } catch {
    return null
  }
}

function MapUpdater({ position }) {
  const map = useMap()
  const [latitude, longitude] = position

  useEffect(() => {
    map.flyTo([latitude, longitude], 8, { duration: 1.2 })
  }, [map, latitude, longitude])
  return null
}


function SatelliteLayerGuide({ layer }) {
  const id = layer?.id || ''

  const cityMarker = [
    'Blue dots',
    'City markers added by FloodGuard AI'
  ]

  const trueColorRows = [
    ['White', 'Clouds'],
    ['Green', 'Vegetation'],
    ['Brown', 'Exposed land and soil'],
    ['Dark areas', 'Water, shadows or darker terrain'],
    cityMarker
  ]

  const guides = {
    VIIRS_NOAA20_CorrectedReflectance_TrueColor: {
      title: 'VIIRS NOAA-20 - True color',
      fullForm: 'Visible Infrared Imaging Radiometer Suite (VIIRS); National Oceanic and Atmospheric Administration (NOAA)',
      meaning: 'An Earth observation instrument aboard NOAA-20, a weather satellite launched in 2017. True color displays Earth in approximately natural visible colors.',
      uses: [
        'Monitor cloud formations',
        'Observe vegetation and water bodies',
        'Examine regional land conditions',
        'Compare satellite observations across dates'
      ],
      rows: trueColorRows,
      note: 'Natural-color imagery alone cannot confirm flooding.'
    },

    VIIRS_NOAA21_CorrectedReflectance_TrueColor: {
      title: 'VIIRS NOAA-21 - True color',
      fullForm: 'Visible Infrared Imaging Radiometer Suite (VIIRS); National Oceanic and Atmospheric Administration (NOAA)',
      meaning: 'An Earth observation instrument aboard NOAA-21, a weather satellite launched in 2022. It captures land, water, vegetation and clouds.',
      uses: [
        'Observe cloud formations',
        'Monitor vegetation and surface water',
        'Examine regional environmental conditions',
        'Compare imagery from different satellite overpasses'
      ],
      rows: trueColorRows,
      note: 'Dark areas may represent water, terrain or shadows. They do not necessarily indicate floods.'
    },

    MODIS_Terra_CorrectedReflectance_TrueColor: {
      title: 'MODIS Terra - True color',
      fullForm: 'Moderate Resolution Imaging Spectroradiometer (MODIS)',
      meaning: 'An Earth observation instrument aboard NASA Terra. This layer displays historical natural-color satellite imagery.',
      uses: [
        'Study historical environmental conditions',
        'Compare landscapes across different dates',
        'Observe vegetation and water bodies',
        'Examine historical weather events'
      ],
      rows: trueColorRows,
      note: 'This layer contains archived satellite imagery, not a live flood map.'
    },

    MODIS_Terra_Cloud_Fraction_Day: {
      title: 'MODIS Terra - Cloud fraction',
      fullForm: 'Moderate Resolution Imaging Spectroradiometer (MODIS)',
      meaning: 'A satellite-derived estimate of the proportion of an observed area covered by clouds during daytime.',
      uses: [
        'Examine regional cloud coverage',
        'Compare cloud conditions across dates',
        'Understand atmospheric conditions',
        'Identify cloud-covered regions in optical imagery'
      ],
      rows: [
        ['Lower legend values', 'Lower cloud coverage'],
        ['Middle legend values', 'Partial cloud coverage'],
        ['Higher legend values', 'Greater cloud coverage'],
        ['Blank or transparent areas', 'Possible missing or masked observations'],
        cityMarker
      ],
      note: 'Cloud coverage does not directly measure rainfall or flood depth.'
    },

    IMERG_Precipitation_Rate_30min: {
      title: 'GPM IMERG - Precipitation rate',
      fullForm: 'Global Precipitation Measurement (GPM); Integrated Multi-satellitE Retrievals for GPM (IMERG)',
      meaning: 'Combines observations from multiple satellites to estimate precipitation intensity at half-hourly intervals, measured in millimetres per hour (mm/h).',
      uses: [
        'Monitor regional precipitation intensity',
        'Identify areas of estimated heavy rainfall',
        'Study rainfall distribution',
        'Support flood monitoring and rainfall analysis'
      ],
      rows: [
        ['Lower legend values', 'Lower precipitation intensity'],
        ['Middle legend values', 'Intermediate precipitation intensity'],
        ['Higher legend values', 'Higher precipitation intensity'],
        ['Blank or transparent areas', 'Possible low precipitation or unavailable observations'],
        cityMarker
      ],
      note: 'Refer to the NASA color legend. Blank areas do not guarantee dry conditions. Rainfall intensity alone cannot confirm flooding.'
    }
  }

  const guide = guides[id]

  if (!guide) return null

  const swatches = {
    'White': '#ffffff',
    'Green': '#52854b',
    'Brown': '#a17c50',
    'Dark areas': '#29303a',
    'Blue dots': '#22b8d5'
  }

  return (
    <div className="satellite-reading-guide">

      <div className="satellite-about-layer">

        <h3>About this satellite layer</h3>

        <h4 className="satellite-guide-layer-name">
          {guide.title}
        </h4>

        <div className="satellite-description-field">
          <strong>Full form</strong>
          <p>{guide.fullForm}</p>
        </div>

        <div className="satellite-description-field">
          <strong>Meaning</strong>
          <p>{guide.meaning}</p>
        </div>

        <div className="satellite-description-field">
          <strong>Practical uses</strong>

          <ul>
            {guide.uses.map((use) => (
              <li key={use}>{use}</li>
            ))}
          </ul>
        </div>

      </div>

      <div className="satellite-interpretation">

        <h3>What you are seeing</h3>

        <div className="satellite-guide-table-wrap">
          <table className="satellite-guide-table">
            <thead>
              <tr>
                <th scope="col">Appearance</th>
                <th scope="col">Likely feature</th>
              </tr>
            </thead>

            <tbody>
              {guide.rows.map(([appearance, meaning]) => (
                <tr key={appearance}>
                  <td>
                    <div className="satellite-appearance">

                      {swatches[appearance] && (
                        <span
                          aria-hidden="true"
                          className="satellite-color-swatch"
                          style={{
                            backgroundColor: swatches[appearance],
                            borderRadius: appearance === 'Blue dots'
                              ? '50%'
                              : '4px'
                          }}
                        />
                      )}

                      <span>{appearance}</span>
                    </div>
                  </td>

                  <td>{meaning}</td>
                </tr>
              ))}
            </tbody>

          </table>
        </div>

        <p className="satellite-guide-note">
          {guide.note}
        </p>

        <p className="satellite-guide-source">
          Imagery provided by NASA Global Imagery Browse Services (GIBS).
          Observation dates and local availability vary by product.
        </p>

      </div>

    </div>
  )
}

function SatellitePage({ selectedCity, setSelectedCity }) {
  const [satelliteLayerId, setSatelliteLayerId] = useState(SATELLITE_LAYERS[0].id)
  const [satelliteDate, setSatelliteDate] = useState('')
  const [satelliteDomain, setSatelliteDomain] = useState(null)
  const [satelliteDomainLoading, setSatelliteDomainLoading] = useState(false)
  const [satelliteDomainError, setSatelliteDomainError] = useState('')
  const [satelliteError, setSatelliteError] = useState('')
  const [satelliteTileStatus, setSatelliteTileStatus] = useState('idle')
  const [satelliteOpacity, setSatelliteOpacity] = useState(1)
  const [satelliteRefresh, setSatelliteRefresh] = useState(0)
  const [satelliteUnavailableDate, setSatelliteUnavailableDate] = useState(false)

  const satelliteLayer = SATELLITE_LAYERS.find((layer) => layer.id === satelliteLayerId)
  const satelliteTime = availableTimeForDate(
    satelliteDomain,
    satelliteDate,
    satelliteLayer?.temporalResolution === '30-minute',
  )

  function updateSatelliteDate(date, domain = satelliteDomain, layer = satelliteLayer) {
    setSatelliteDate(date)
    if (!date || !domain) return
    const available = availableTimeForDate(
      domain,
      date,
      layer?.temporalResolution === '30-minute',
    )
    setSatelliteUnavailableDate(!available)
    setSatelliteError(available ? '' : `NASA GIBS has no ${layer?.temporalResolution} imagery for ${date}.`)
    setSatelliteTileStatus(available ? 'loading' : 'idle')
  }

  useEffect(() => {
    let cancelled = false

    async function fetchSatelliteDomain() {
      setSatelliteDomainLoading(true)
      setSatelliteDomain(null)
      setSatelliteDate('')
      setSatelliteDomainError('')
      setSatelliteError('')
      setSatelliteTileStatus('idle')
      setSatelliteUnavailableDate(false)
      try {
        const url = `${NASA_WMTS}/1.0.0/${satelliteLayer.id}/default/${satelliteLayer.matrix}/all/all.xml`
        const response = await axios.get(url, { responseType: 'text', timeout: 15000 })
        const xml = new DOMParser().parseFromString(response.data, 'application/xml')
        const domainNode = xml.getElementsByTagNameNS('*', 'DimensionDomain')[0]
          ?.getElementsByTagNameNS('*', 'Domain')[0]
        if (xml.getElementsByTagName('parsererror').length || !domainNode?.textContent) {
          throw new Error('NASA GIBS returned an invalid temporal availability document.')
        }
        const domain = getLayerDomain(domainNode.textContent.trim())
        if (!domain.latest || !domain.earliest) {
          throw new Error('NASA GIBS did not publish an available date range for this layer.')
        }
        if (cancelled) return
        setSatelliteDomain(domain)
        const latestDate = recommendedDate(domain, satelliteLayer)
        const latestAvailable = availableTimeForDate(
          domain,
          latestDate,
          satelliteLayer?.temporalResolution === '30-minute',
        )
        setSatelliteDate(latestDate)
        setSatelliteUnavailableDate(!latestAvailable)
        setSatelliteError(
          latestAvailable ? '' : `NASA GIBS has no ${satelliteLayer?.temporalResolution} imagery for ${latestDate}.`,
        )
        setSatelliteTileStatus(latestAvailable ? 'loading' : 'idle')
      } catch (requestError) {
        if (!cancelled) {
          setSatelliteDomain(null)
          setSatelliteDomainError(requestError?.response?.status
            ? `NASA GIBS availability request failed (${requestError.response.status}).`
            : requestError?.message || 'Could not load NASA GIBS layer availability.')
        }
      } finally {
        if (!cancelled) setSatelliteDomainLoading(false)
      }
    }

    fetchSatelliteDomain()
    return () => {
      cancelled = true
    }
  }, [satelliteLayer, satelliteRefresh])

  const satelliteUrl = satelliteTime
    ? `${NASA_WMTS}/${satelliteLayer.id}/default/${satelliteTime}/${satelliteLayer.matrix}/{z}/{y}/{x}.${satelliteLayer.format}`
    : ''
  const satelliteLatestDate = satelliteDomain?.latest?.slice(0, 10) ?? ''

  return (
    <section className="satellite-section panel">
      <div className="panel-header satellite-heading">
        <div><p>NASA EARTH OBSERVATIONS</p><h2>Satellite imagery</h2></div>
        <div className="satellite-refresh-status">
          <span className={satelliteTileStatus === 'loaded' ? 'satellite-dot ready' : 'satellite-dot'} />
          <span>{satelliteDomainLoading
            ? 'Checking availability'
            : satelliteTileStatus === 'blank'
              ? 'Some imagery not visible'
              : satelliteTileStatus === 'error'
                ? 'Tile loading error'
                : satelliteTileStatus === 'unverified'
                  ? 'Coverage unverified'
                  : satelliteTileStatus === 'loaded'
                    ? 'Tiles received'
                    : 'Date-stamped observations'}</span>
        </div>
      </div>

      <div className="satellite-controls">
        <label className="sat-control layer-control">
          <Layers size={15} />
          <span>Layer</span>
          <select
            value={satelliteLayerId}
            onChange={(event) => {
              const nextLayerId = event.target.value
              
              setSatelliteLayerId(nextLayerId)
              setSatelliteError('')
              setSatelliteUnavailableDate(false)
              setSatelliteTileStatus('idle')
              setSatelliteDomain(null)
              setSatelliteDate('')
            }}
            aria-label="Satellite imagery layer"
          >
            {SATELLITE_LAYERS.map((layer) => <option value={layer.id} key={layer.id}>{layer.name}</option>)}
          </select>
        </label>
        <label className="sat-control date-control">
          <CalendarDays size={15} />
          <span>Observation date</span>
          <input
            type="date"
            value={satelliteDate}
            min={satelliteDomain?.earliest?.slice(0, 10) ?? ''}
            max={satelliteLatestDate}
            disabled={!satelliteDomain || satelliteDomainLoading}
            onChange={(event) => updateSatelliteDate(event.target.value)}
          />
        </label>
        <button className="sat-latest-button" disabled={!satelliteLatestDate || satelliteDomainLoading} onClick={() => updateSatelliteDate(recommendedDate(satelliteDomain, satelliteLayer))}>
          Latest suggested
        </button>
        <button
          className="sat-refresh-button"
          aria-label="Refresh satellite layer availability and imagery"
          title="Refresh NASA GIBS"
          onClick={() => {
            setSatelliteError('')
            setSatelliteTileStatus('loading')
            setSatelliteRefresh((count) => count + 1)
          }}
        >
          <RefreshCw size={15} /> Refresh
        </button>
        <label className="opacity-control">
          <span>Opacity</span>
          <input
            type="range"
            min="20"
            max="100"
            value={Math.round(satelliteOpacity * 100)}
            onChange={(event) => setSatelliteOpacity(Number(event.target.value) / 100)}
            aria-label="Satellite layer opacity"
          />
          <strong>{Math.round(satelliteOpacity * 100)}%</strong>
        </label>
      </div>

      <div className="satellite-map-wrap">
        <MapContainer
          key="satellite-map"
          center={[selectedCity.lat, selectedCity.lon]}
          zoom={7}
          minZoom={5}
          maxZoom={12}
          scrollWheelZoom
          zoomControl
          className="satellite-map"
        >
          <TileLayer
            className="satellite-basemap"
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
            url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          />
          {!satelliteUnavailableDate && satelliteUrl && (
            <TileLayer
              key={`${satelliteLayer.id}-${satelliteTime}-${satelliteRefresh}`}
              url={satelliteUrl}
              className="satellite-observation-tiles"
              crossOrigin={satelliteLayer.id.includes('TrueColor') ? 'anonymous' : false}
              opacity={satelliteOpacity}
              maxNativeZoom={satelliteLayer.maxZoom}
              attribution={satelliteLayer.attribution}
              eventHandlers={{
                loading: () => {
                  setSatelliteTileStatus('loading')
                  setSatelliteError('')
                },
                tileload: (event) => {

                  if (!satelliteLayer.id.includes('TrueColor')) return

                  const visible = containsVisibleImage(event.tile)

                  if (visible === false) {

                    event.tile.style.visibility = 'hidden'

                    setSatelliteTileStatus(status =>
                      status === 'error' ? status : 'blank'
                    )

                    setSatelliteError(
                      'Some True color tiles contain no visible imagery. ' +
                      'Try another date or satellite. The map underneath is not satellite imagery.'
                    )

                  } else if (visible === null) {

                    setSatelliteTileStatus(status =>
                      ['error', 'blank'].includes(status)
                        ? status : 'unverified'
                    )
                  }
                },

                load: () => {
                  setSatelliteTileStatus(status =>
                    ['error', 'blank', 'unverified'].includes(status)
                      ? status : 'loaded'
                  )
                },
                tileerror: () => {
                  setSatelliteTileStatus('error')
                  setSatelliteError('One or more NASA GIBS tiles could not be loaded for this layer and date. Try another date or layer.')
                },
              }}
            />
          )}
          <MapUpdater position={[selectedCity.lat, selectedCity.lon]} />
          {CITIES.map((city) => (
            <CircleMarker
              key={`sat-${city.name}`}
              center={[city.lat, city.lon]}
              radius={city.name === selectedCity.name ? 7 : 4}
              pathOptions={{ color: '#67e8f9', fillColor: '#0891b2', fillOpacity: 0.8, weight: 1.5 }}
              eventHandlers={{ click: () => setSelectedCity(city) }}
            >
              <Tooltip direction="top" offset={[0, -4]} opacity={1}>{city.name}</Tooltip>
            </CircleMarker>
          ))}
        </MapContainer>
        <div className="satellite-selected-location">
          <span>LOCATION</span>
          <strong>{selectedCity.name}, Tamil Nadu</strong>
        </div>
        {satelliteTileStatus === 'loading' && !satelliteDomainLoading && (
          <div className="satellite-map-message"><RefreshCw size={17} className="spin" /> Loading NASA imagery tiles...</div>
        )}
        {satelliteDomainLoading && (
          <div className="satellite-map-message"><RefreshCw size={17} className="spin" /> Checking NASA GIBS date availability...</div>
        )}
        {(satelliteError || satelliteDomainError) && (
          <div className="satellite-map-error"><AlertTriangle size={17} />{satelliteError || satelliteDomainError}</div>
        )}
      </div>

      <SatelliteLayerGuide layer={satelliteLayer} />

      <div className="satellite-info-row">
        <div className="satellite-observation">
          <strong>Observation time</strong>
          <span>
            {satelliteTime
              ? satelliteLayer.temporalResolution === '30-minute'
                ? `${satelliteTime.replace('T', ' ').replace('Z', '')} UTC`
                : `${satelliteTime} · daily product`
              : satelliteDomainLoading ? 'Checking layer availability...' : 'Not available'}
          </span>
          <small>NASA GIBS availability metadata · imagery is archived/date-stamped, not continuously live</small>
        </div>
        {satelliteLayer?.legend && (
          <a className="satellite-legend" href={satelliteLayer.legend} target="_blank" rel="noreferrer">
            <span>Layer legend</span><img src={satelliteLayer.legend} alt={`${satelliteLayer.name} legend`} />
          </a>
        )}
        <div className="satellite-attribution">
          <strong>Source</strong>
          <span><a href="https://earthdata.nasa.gov/gibs" target="_blank" rel="noreferrer">NASA Global Imagery Browse Services (GIBS)</a></span>
          <small>Map base: OpenStreetMap contributors</small>
        </div>
      </div>
    </section>
  )
}

export default SatellitePage
