function csvCell(value) {
  return `"${String(value).replaceAll('"', '""')}"`
}

export function createRainfallCsv(data) {
  const rows = [
    ['record_type', 'period_or_interval_start_utc', 'interval_or_window_end_utc', 'IMERG_rate_mm_per_hour', 'IMERG_interval_amount_mm', 'IMERG_accumulation_mm', 'IMERG_valid_intervals', 'Open_Meteo_hourly_amount_mm', 'Open_Meteo_accumulation_mm', 'Open_Meteo_valid_hours'],
  ]
  for (const [period, comparison] of Object.entries(data.accumulations)) {
    rows.push([
      `accumulation_${period}`,
      comparison.imerg.window_start_utc,
      comparison.imerg.window_end_utc,
      '',
      '',
      comparison.imerg.value_mm ?? '',
      `${comparison.imerg.available_intervals}/${comparison.imerg.expected_intervals}`,
      '',
      comparison.open_meteo.value_mm ?? '',
      `${comparison.open_meteo.available_hours}/${comparison.open_meteo.expected_hours}`,
    ])
  }
  for (const item of data.daily_trend) {
    rows.push([
      'daily_accumulation',
      item.window_start_utc,
      item.window_end_utc,
      '',
      '',
      item.imerg.value_mm ?? '',
      `${item.imerg.available_intervals}/${item.imerg.expected_intervals}`,
      '',
      item.open_meteo.value_mm ?? '',
      `${item.open_meteo.available_hours}/${item.open_meteo.expected_hours}`,
    ])
  }
  for (const item of data.intensity_series) {
    rows.push([
      '30_minute_interval',
      item.time_start_utc,
      item.time_end_utc,
      item.rate_mm_per_hour ?? '',
      item.interval_rain_mm ?? '',
      '',
      item.missing ? 'missing' : '1/1',
      item.open_meteo_hourly_precip_mm ?? '',
      '',
      item.open_meteo_hourly_precip_mm == null ? '' : '1/1',
    ])
  }
  return rows.map((row) => row.map(csvCell).join(',')).join('\r\n')
}
