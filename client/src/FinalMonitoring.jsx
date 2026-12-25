
import { useEffect, useState } from 'react'
import './FinalMonitoring.css'

const guides = {
  overview: [
    'Overview',
    'Displays weather and monitoring information for the selected location.',
    'Combines existing weather services and model readiness information.',
    'Monitoring locations are reference points, not district-wide flood assessments.'
  ],
  map: [
    'Flood Map',
    'Displays geographical monitoring locations.',
    'OpenStreetMap provides the basemap. Available saved radar overlays represent experimental surface-change candidates.',
    'City markers and experimental overlays do not establish confirmed inundation.'
  ],
  weather: [
    'Weather',
    'Displays current modeled weather and upcoming forecasts.',
    'Open-Meteo supplies temperature, precipitation and wind information.',
    'Forecasts may change and are not direct ground-station measurements.'
  ],
  sources: [
    'Data Sources',
    'Explains the information providers used by FloodGuard AI.',
    'Satellite observations, weather models, terrain data and official alerts are collected through their respective services.',
    'Each source has different coverage, observation dates and limitations.'
  ],
  analytics: [
    'Rainfall Analytics',
    'Displays rainfall patterns and accumulated precipitation.',
    'Rainfall observations are organized by location and observation period.',
    'Satellite rainfall estimates do not directly measure flood extent.'
  ],
  satellite: [
    'Satellite',
    'Displays date-stamped Earth observation imagery.',
    'VIIRS and MODIS show surface or cloud observations. GPM IMERG estimates precipitation.',
    'Clouds, shadows and water can have similar appearances. Blue markers identify cities, not flooded areas.'
  ],
  'flood-detection': [
    'Flood Detection',
    'Checks rainfall and available official flood-related alerts for the selected city.',
    'Weather information, IMERG rainfall estimates and NDMA SACHET alert records are retrieved from existing services.',
    'Rainfall alone cannot confirm flooding. Missing official alerts do not mean the area is safe.'
  ],
  'model-readiness': [
    'AI Risk Assessment',
    'Uses a research Random Forest model to study factors associated with historical inundation.',
    'The model uses 24-hour rainfall, 72-hour rainfall, elevation, terrain slope and drainage density. It was trained and evaluated using 6,599 samples, 10 historical events and 340 spatial blocks.',
    'Historical combined holdout accuracy was 81.12%, but the recent exploratory evaluation detected none of six flooded samples. Live predictions remain disabled. River forecasts and official alerts are separate information sources.'
  ],
  history: [
    'Analysis History',
    'Displays previously saved analyses associated with your account.',
    'Saved research results can be retrieved through the existing user-record API.',
    'Historical analysis results do not describe current conditions.'
  ]
}

export function PageGuide({ page }) {
  const guide = guides[page]
  if (!guide) return null

  return (
    <section className="panel final-guide">
      <h2>What is {guide[0]}?</h2>
      <p>{guide[1]}</p>
      <h3>How does it work?</h3>
      <p>{guide[2]}</p>
      <h3>How to interpret the information</h3>
      <p>{guide[3]}</p>
    </section>
  )
}

const number = value =>
  Number.isFinite(value)
    ? `${value.toFixed(2)} mm`
    : 'Unavailable'

function featureValue(data, name) {
  const objects = [
    data?.features,
    data?.inputs,
    data?.values,
    data?.current_features,
    data?.rainfall,
    data
  ]
  for (const object of objects) {
    const value = object?.[name]
    if (Number.isFinite(value)) return value
    if (Number.isFinite(value?.value)) return value.value
  }
  return null
}

function cityMatches(record, name) {
  const aliases = {
    Kanyakumari: ['kanyakumari', 'kanniyakumari'],
    Thoothukudi: ['thoothukudi', 'thoothukkudi', 'tuticorin'],
    Tiruchirappalli: ['tiruchirappalli', 'trichy', 'tiruchi']
  }

  const areas = JSON.stringify([
    record.area,
    record.areas,
    record.area_desc,
    record.areaDesc,
    record.area_description,
    record.area_descriptions,
    record.districts,
    record.affected_areas
  ]).toLowerCase().replace(/[^a-z0-9]+/g, ' ')

  return (aliases[name] || [name.toLowerCase()])
    .some(alias => (` ${areas} `).includes(` ${alias} `))
}

export function CityFloodCheck({
  city, api, current, weekRain, weatherLoading,
  weatherError, updatedAt, refresh
}) {

  const [featureResult, setFeatureResult] = useState(null)
  const [alertResult, setAlertResult] = useState(null)
  const [revision, setRevision] = useState(0)
  const [clock, setClock] = useState(0)

  const requestKey = JSON.stringify([
    city.name, city.lat, city.lon, refresh, revision
  ])

  const features = featureResult?.key === requestKey
    ? featureResult.data : null

  const alerts = alertResult?.key === requestKey
    ? alertResult.data : null

  const featureError = featureResult?.key === requestKey
    && featureResult.error

  const alertError = alertResult?.key === requestKey
    && alertResult.error

  const now = Math.max(clock,
    alertResult?.key === requestKey
      ? (alertResult.checkedAt ?? 0) : 0
  )

  useEffect(() => {
    const timer = setInterval(() => setClock(Date.now()), 30000)
    return () => clearInterval(timer)
  }, [])

  useEffect(() => {
    const controller = new AbortController()

    api.get('/api/model/features', {
      params: { lat: city.lat, lon: city.lon, name: city.name },
      signal: controller.signal,
      timeout: 180000
    }).then(({ data }) => {
      if (!controller.signal.aborted)
        setFeatureResult({ key: requestKey, data, error: false })
    }).catch(() => {
      if (!controller.signal.aborted)
        setFeatureResult({ key: requestKey, data: null, error: true })
    })

    api.get('/api/alerts/official', {
      signal: controller.signal,
      timeout: 160000
    }).then(({ data }) => {
      if (!controller.signal.aborted)
        setAlertResult({
          key: requestKey, data, error: false, checkedAt: Date.now()
        })
    }).catch(() => {
      if (!controller.signal.aborted)
        setAlertResult({ key: requestKey, data: null, error: true })
    })

    return () => controller.abort()
  }, [api, city.name, city.lat, city.lon, requestKey])

  const records = Array.isArray(alerts?.records)
    ? alerts.records : []

  const relevant = records.filter(record =>
    cityMatches(record, city.name) &&
    /flood|inundation/i.test(record.event || '') &&
    !/expired|cancelled|canceled/i.test(record.validity || '') &&
    (!record.status || /^actual$/i.test(record.status)) &&
    !/^cancel$/i.test(record.msgType || record.msg_type || '') &&
    Number.isFinite(Date.parse(record.expires)) &&
    Date.parse(record.expires) > now
  )

  const weatherReady = !weatherLoading && !weatherError

  const status = relevant.length
    ? 'Official flood-related alert record returned'
    : 'Flood status unverified'

  return (
    <section className="panel final-check">
      <div className="panel-header">
        <div>
          <p>CITY MONITORING</p>
          <h2>Flood Detection - {city.name}</h2>
        </div>
        <button onClick={() => setRevision(v => v + 1)}>
          Refresh data
        </button>
      </div>

      <div className="final-status">
        <h2>{status}</h2>
        <p>Confirmed local inundation has not been established.</p>
      </div>

      <div className="final-metrics">
        {[
          ['Current precipitation',
            weatherLoading ? 'Loading...' :
            number(weatherReady ? current?.precipitation : null)],
          ['Rainfall - past 24 hours',
            !features && !featureError ? 'Loading...' :
            number(featureValue(features, 'rainfall_24h_mm'))],
          ['Rainfall - past 72 hours',
            !features && !featureError ? 'Loading...' :
            number(featureValue(features, 'rainfall_72h_mm'))],
          ['7-day forecast rainfall',
            weatherLoading ? 'Loading...' :
            number(weatherReady ? weekRain : null)]
        ].map(([label, value]) => (
          <div className="final-metric" key={label}>
            <p>{label}</p>
            <h2>{value}</h2>
          </div>
        ))}
      </div>

      <h3>Official disaster alerts - {city.name}</h3>

      {alertError ? (
        <p>Official alerts unavailable.</p>
      ) : !alerts ? (
        <p>Checking NDMA SACHET...</p>
      ) : relevant.length ? (
        relevant.map((record, index) => (
          <div className="final-status" key={index}>
            <strong>{record.event}</strong>
            <p>Authority: {record.sender || 'Not provided'}</p>
            <p>Validity: {record.validity || 'Unverified'}</p>
            <p>Expiry: {record.expires}</p>
          </div>
        ))
      ) : (
        <p>No applicable non-expired flood-related record
          identified in the retrieved data. This is not an all-clear.</p>
      )}

      {featureError && <p>Satellite rainfall data unavailable.</p>}

      <p>Weather last refreshed: {
        updatedAt ? new Date(updatedAt).toLocaleString('en-IN') : 'Unavailable'
      }</p>

      <p>Sources: NASA IMERG, Open-Meteo and NDMA SACHET.</p>
      <p>Research monitoring only. No validated live AI prediction is produced.</p>
    </section>
  )
}
