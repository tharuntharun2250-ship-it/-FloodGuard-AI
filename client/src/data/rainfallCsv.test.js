import assert from 'node:assert/strict'
import test from 'node:test'
import { createRainfallCsv } from './rainfallCsv.js'

test('CSV contains period accumulations, interval rate and missing markers', () => {
  const report = {
    accumulations: {
      '24h': {
        imerg: {
          window_start_utc: '2026-12-23T00:00:00Z',
          window_end_utc: '2026-12-24T00:00:00Z',
          value_mm: 12.5,
          available_intervals: 48,
          expected_intervals: 48,
        },
        open_meteo: {
          value_mm: 11,
          available_hours: 24,
          expected_hours: 24,
        },
      },
    },
    daily_trend: [],
    intensity_series: [
      {
        time_start_utc: '2026-12-23T23:30:00Z',
        time_end_utc: '2026-12-23T23:59:59Z',
        rate_mm_per_hour: 2,
        interval_rain_mm: 1,
        open_meteo_hourly_precip_mm: null,
        missing: false,
      },
      {
        time_start_utc: '2026-12-24T00:00:00Z',
        time_end_utc: '2026-12-24T00:29:59Z',
        rate_mm_per_hour: null,
        interval_rain_mm: null,
        open_meteo_hourly_precip_mm: null,
        missing: true,
      },
    ],
  }

  const csv = createRainfallCsv(report)
  assert.match(csv, /"IMERG_rate_mm_per_hour"/)
  assert.match(csv, /"accumulation_24h".*"12\.5".*"48\/48".*"11".*"24\/24"/)
  assert.match(csv, /"30_minute_interval".*"2".*"1"/)
  assert.match(csv, /"2026-12-24T00:29:59Z","","","","missing"/)
})

test('CSV preserves unavailable totals and incomplete coverage', () => {
  const report = {
    accumulations: {},
    daily_trend: [{
      window_start_utc: '2026-12-23T00:00:00Z',
      window_end_utc: '2026-12-24T00:00:00Z',
      imerg: { value_mm: null, available_intervals: 47, expected_intervals: 48 },
      open_meteo: { value_mm: null, available_hours: 23, expected_hours: 24 },
    }],
    intensity_series: [],
  }
  const csv = createRainfallCsv(report)
  assert.match(csv, /"daily_accumulation"/)
  assert.match(csv, /"47\/48"/)
  assert.match(csv, /"23\/24"/)
  assert.doesNotMatch(csv, /"null"/)
})
