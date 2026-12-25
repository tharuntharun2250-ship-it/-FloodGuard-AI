function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;')
}

function text(value) {
  return value == null || value === '' ? 'Unavailable' : escapeHtml(value)
}

function amount(value) {
  return Number.isFinite(value) ? `${escapeHtml(value)} mm` : 'Unavailable'
}

function coverage(summary, satellite) {
  if (!summary) return 'Unavailable'
  const available = satellite ? summary.available_intervals : summary.available_hours
  const expected = satellite ? summary.expected_intervals : summary.expected_hours
  if (!Number.isFinite(available) || !Number.isFinite(expected)) return 'Unavailable'

  const missing = Math.max(0, expected - available)
  const unit = satellite ? '30-minute intervals' : 'hours'
  const completeness = summary.complete === true
    ? 'Complete'
    : summary.complete === false
      ? 'Incomplete'
      : 'Completeness not provided'
  return `${escapeHtml(available)}/${escapeHtml(expected)} valid ${unit}; ${escapeHtml(missing)} missing; ${completeness}`
}

function totalStatus(summary) {
  if (!summary || !Number.isFinite(summary.value_mm)) {
    return summary?.complete === false ? 'Unavailable — incomplete coverage' : 'Unavailable'
  }
  if (summary.complete === false) return `${amount(summary.value_mm)} (incomplete)`
  if (summary.complete === true) return `${amount(summary.value_mm)} (complete)`
  return `${amount(summary.value_mm)} (completeness not provided)`
}

function periodLabel(period) {
  return period === '168h' ? '7-day total' : `${period.replace('h', '')}-hour total`
}

function periodRow(period, comparison) {
  const satellite = comparison?.imerg
  const model = comparison?.open_meteo
  return `<tr>
    <th scope="row">${escapeHtml(periodLabel(period))}</th>
    <td>${text(satellite?.window_start_utc)} – ${text(satellite?.window_end_utc)}</td>
    <td>${totalStatus(satellite)}</td>
    <td>${coverage(satellite, true)}</td>
    <td>${totalStatus(model)}</td>
    <td>${coverage(model, false)}</td>
  </tr>`
}

function detailRow(label, value) {
  return `<dt>${escapeHtml(label)}</dt><dd>${text(value)}</dd>`
}

function locationCoordinate(location) {
  if (!Number.isFinite(location?.latitude) || !Number.isFinite(location?.longitude)) return 'Unavailable'
  return `${escapeHtml(location.latitude)}, ${escapeHtml(location.longitude)}`
}

function observationStatus(observation) {
  if (!observation) return 'Unavailable'
  if (observation.missing === true) return 'Missing / invalid observation'
  if (observation.missing === false) {
    return `Rate: ${amount(observation.rate_mm_per_hour)}; 30-minute amount: ${amount(observation.interval_rain_mm)}`
  }
  return 'Observation status not provided'
}

function missingIntervalSummary(data) {
  const missing = data?.missing_interval_count
  const expected = data?.expected_interval_count
  if (!Number.isFinite(missing)) return 'Unavailable'
  return Number.isFinite(expected)
    ? `${escapeHtml(missing)} missing/invalid of ${escapeHtml(expected)} expected 30-minute intervals`
    : `${escapeHtml(missing)} missing/invalid 30-minute intervals`
}

function safeFilenamePart(value) {
  const normalized = String(value ?? 'location')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return normalized || 'location'
}

export function createFloodguardHtmlReport(data) {
  const report = data && typeof data === 'object' ? data : {}
  const location = report.location ?? {}
  const product = report.product ?? {}
  const observation = report.observation
  const model = report.model ?? {}
  const periods = ['24h', '48h', '72h', '168h']
  const sevenDay = report.accumulations?.['168h']?.imerg
  const selectedPeriod = sevenDay
    ? `${text(sevenDay.window_start_utc)} – ${text(sevenDay.window_end_utc)}`
    : 'Unavailable'
  const attribution = report.attribution
  const productSource = product.source_url

  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>FloodGuard rainfall report — ${text(location.name)}</title>
  <style>
    :root { color-scheme: light; font-family: Arial, Helvetica, sans-serif; color: #172033; background: #fff; }
    body { max-width: 1100px; margin: 0 auto; padding: 32px; line-height: 1.5; }
    h1, h2 { color: #102a43; }
    h1 { margin-bottom: 4px; }
    .subtitle, .muted { color: #526579; }
    .notice { border-left: 4px solid #d97706; background: #fff7ed; padding: 12px 16px; margin: 20px 0; }
    table { border-collapse: collapse; width: 100%; margin: 12px 0 24px; }
    th, td { border: 1px solid #cbd5e1; padding: 9px; text-align: left; vertical-align: top; }
    thead { background: #eaf2f8; }
    dl { display: grid; grid-template-columns: minmax(180px, 1fr) 2fr; gap: 6px 16px; }
    dt { font-weight: 700; }
    dd { margin: 0; overflow-wrap: anywhere; }
    @media print { body { max-width: none; padding: 0; } }
    @media (max-width: 720px) { body { padding: 16px; } table { font-size: 13px; } th, td { padding: 6px; } }
  </style>
</head>
<body>
  <h1>FloodGuard rainfall report</h1>
  <p class="subtitle">Location: <strong>${text(location.name)}</strong> · Reference coordinate: ${locationCoordinate(location)}</p>
  <p><strong>Selected analysis period (7 days, UTC):</strong> ${selectedPeriod}</p>
  <p><strong>Analysis window end:</strong> ${text(report.analysis_window_end_utc)} · <strong>IMERG data retrieved:</strong> ${text(report.retrieved_at_utc)}</p>

  <h2>Rainfall totals</h2>
  <p>IMERG satellite-derived estimates and Open-Meteo model estimates are reported separately. An incomplete or unavailable total is not replaced with zero.</p>
  <table>
    <thead><tr><th>Period</th><th>IMERG window (UTC)</th><th>IMERG total</th><th>IMERG coverage / completeness</th><th>Open-Meteo model estimate</th><th>Model coverage / completeness</th></tr></thead>
    <tbody>${periods.map((period) => periodRow(period, report.accumulations?.[period])).join('')}</tbody>
  </table>

  <h2>IMERG product and observation</h2>
  <dl>
    ${detailRow('Product', product.name)}
    ${detailRow('Collection', product.collection)}
    ${detailRow('Version', product.version)}
    ${detailRow('Observation interval start (UTC)', observation?.time_start_utc)}
    ${detailRow('Observation interval end (UTC)', observation?.time_end_utc)}
    ${detailRow('Latest observation', observationStatus(observation))}
    ${detailRow('Temporal resolution', product.temporal_resolution)}
    ${detailRow('Missing / invalid intervals in seven-day window', missingIntervalSummary(report))}
    ${detailRow('Spatial sampling method', location.spatial_method)}
  </dl>

  <h2>Separate Open-Meteo model source</h2>
  <dl>
    ${detailRow('Source', model.source)}
    ${detailRow('Model data retrieved (UTC)', model.retrieved_at_utc)}
    ${detailRow('Temporal resolution', model.temporal_resolution)}
    ${detailRow('Quantity', model.quantity)}
    ${detailRow('Model retrieval issue', report.model_error)}
  </dl>

  <h2>Source attribution</h2>
  <dl>
    ${detailRow('Report attribution', attribution)}
    ${detailRow('NASA product documentation URL (provided by API)', productSource)}
    <dt>Open-Meteo attribution</dt><dd>Open-Meteo precipitation model data. See <a href="https://open-meteo.com/">https://open-meteo.com/</a>.</dd>
  </dl>

  <aside class="notice">
    <strong>Important caveats:</strong> IMERG values are satellite-derived estimates sampled at the nearest grid cell; a selected city or district reference is not a district-wide average. Open-Meteo values are model estimates. Neither source is a ground-station measurement, and rainfall totals or intensity are not a confirmed flood-risk classification. Missing or incomplete data may affect interpretation.
  </aside>
  <p class="muted">Generated from the FloodGuard rainfall API payload. Use your browser’s Print command to print or save this report as PDF. Timestamps are shown as supplied by the API and marked UTC where applicable.</p>
</body>
</html>`
}

export function downloadFloodguardHtmlReport(data, options = {}) {
  if (typeof document === 'undefined' || typeof URL === 'undefined' || typeof Blob === 'undefined') {
    throw new Error('HTML report download requires a browser environment.')
  }
  const locationName = data?.location?.name
  const endDate = typeof data?.analysis_window_end_utc === 'string'
    ? data.analysis_window_end_utc.slice(0, 10)
    : 'analysis'
  const filename = options.filename
    ?? `floodguard-rainfall-${safeFilenamePart(locationName)}-${safeFilenamePart(endDate)}.html`
  const blob = new Blob([createFloodguardHtmlReport(data)], { type: 'text/html;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = safeFilenamePart(filename).replace(/-html$/, '') + '.html'
  anchor.hidden = true
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
