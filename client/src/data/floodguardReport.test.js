import assert from 'node:assert/strict'
import test from 'node:test'
import { createFloodguardHtmlReport } from './floodguardReport.js'

function validPayload() {
  const periods = ['24h', '48h', '72h', '168h']
  const accumulations = Object.fromEntries(periods.map((period, index) => {
    const hours = [24, 48, 72, 168][index]
    return [period, {
      imerg: {
        window_start_utc: `2026-12-${String(24 - hours / 24).padStart(2, '0')}T00:00:00Z`,
        window_end_utc: '2026-12-24T00:00:00Z',
        value_mm: 12.5 + index,
        available_intervals: hours * 2,
        expected_intervals: hours * 2,
        complete: true,
        coverage_fraction: 1,
      },
      open_meteo: {
        value_mm: 11 + index,
        available_hours: hours,
        expected_hours: hours,
        complete: true,
        coverage_fraction: 1,
      },
    }]
  }))

  return {
    location: {
      name: 'Chennai',
      latitude: 13.0827,
      longitude: 80.2707,
      spatial_method: 'Nearest native IMERG grid cell; not a district-wide spatial average.',
    },
    product: {
      name: 'GPM IMERG Early Run',
      collection: 'GPM_3IMERGHHE',
      version: '07',
      temporal_resolution: '30 minutes',
      source_url: 'https://disc.gsfc.nasa.gov/datasets/GPM_3IMERGHHE_07/summary',
    },
    observation: {
      time_start_utc: '2026-12-23T23:30:00Z',
      time_end_utc: '2026-12-23T23:59:59Z',
      rate_mm_per_hour: 2,
      interval_rain_mm: 1,
      missing: false,
    },
    analysis_window_end_utc: '2026-12-24T00:00:00Z',
    retrieved_at_utc: '2026-12-24T00:05:00Z',
    accumulations,
    missing_interval_count: 0,
    expected_interval_count: 336,
    model: {
      source: 'Open-Meteo Historical Weather API',
      retrieved_at_utc: '2026-12-24T00:04:00Z',
      temporal_resolution: '1 hour',
      quantity: 'precipitation accumulation in the preceding hour (mm)',
    },
    model_error: null,
    attribution: 'NASA GPM IMERG Early Run, distributed by NASA GES DISC; Open-Meteo estimates shown separately.',
  }
}

test('creates a printable report with actual totals, coverage, provenance, and caveats', () => {
  const html = createFloodguardHtmlReport(validPayload())
  assert.match(html, /<!doctype html>/i)
  assert.match(html, /Chennai/)
  assert.match(html, /12\.5 mm \(complete\)/)
  assert.match(html, /48\/48 valid 30-minute intervals; 0 missing; Complete/)
  assert.match(html, /Open-Meteo model estimate/)
  assert.match(html, /GPM IMERG Early Run/)
  assert.match(html, /2026-12-24T00:05:00Z/)
  assert.match(html, /ground-station measurement/)
  assert.match(html, /confirmed flood-risk classification/)
  assert.match(html, /@media print/)
  assert.doesNotMatch(html, /<script\b|<[^>]+\son[a-z]+\s*=|@import|<link\b/i)
})

test('marks missing observations and incomplete totals without substituting zero', () => {
  const payload = validPayload()
  payload.observation = { time_end_utc: null, rate_mm_per_hour: null, interval_rain_mm: null, missing: true }
  payload.accumulations['24h'].imerg = {
    value_mm: null,
    available_intervals: 47,
    expected_intervals: 48,
    complete: false,
  }
  payload.accumulations['24h'].open_meteo = {
    value_mm: null,
    available_hours: 23,
    expected_hours: 24,
    complete: false,
  }

  const html = createFloodguardHtmlReport(payload)
  assert.match(html, /Missing \/ invalid observation/)
  assert.match(html, /Unavailable — incomplete coverage/)
  assert.match(html, /47\/48 valid 30-minute intervals; 1 missing; Incomplete/)
  assert.match(html, /23\/24 valid hours; 1 missing; Incomplete/)
  assert.doesNotMatch(html, />0 mm</)
})

test('escapes hostile location and attribution values and never uses API URLs as links', () => {
  const payload = validPayload()
  payload.location.name = '<img src=x onerror="alert(1)"> & location'
  payload.attribution = '</dd><script>alert("source")</script>'
  payload.model.source = 'Open-Meteo"><script>alert(2)</script>'
  payload.product.source_url = 'javascript:alert(3)'

  const html = createFloodguardHtmlReport(payload)
  assert.match(html, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt; &amp; location/)
  assert.match(html, /&lt;\/dd&gt;&lt;script&gt;alert\(&quot;source&quot;\)&lt;\/script&gt;/)
  assert.match(html, /Open-Meteo&quot;&gt;&lt;script&gt;alert\(2\)&lt;\/script&gt;/)
  assert.match(html, /javascript:alert\(3\)/)
  assert.doesNotMatch(html, /<img\b|<script\b|href="javascript:/i)
})
