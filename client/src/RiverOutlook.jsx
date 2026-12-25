
import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import {
  ResponsiveContainer,
  LineChart,
  Line,
  CartesianGrid,
  XAxis,
  YAxis,
  Tooltip,
  Legend
} from 'recharts'
import api from './data/api'
import './RiverOutlook.css'

export default function RiverOutlook({ city }) {


  const [state, setState] = useState(null)
  const [refresh, setRefresh] = useState(0)

  const lat = Number(city?.lat)
  const lon = Number(city?.lon)
  const validLocation = Number.isFinite(lat) && Number.isFinite(lon)
  const key = `${lat}:${lon}:${refresh}`

  const data = validLocation && state?.key === key ? state.data : null
  const loading = validLocation && state?.key !== key
  const error = !validLocation
    ? 'Location coordinates unavailable.'
    : state?.key === key ? state.error : ''

  useEffect(() => {
    const controller = new AbortController()

    if (!validLocation) return () => controller.abort()

    api.get('/api/forecast/river', {
      params: { lat, lon },
      timeout: 60000,
      signal: controller.signal
    }).then(({ data }) => {
      if (!controller.signal.aborted)
        setState({ key, data, error: '' })
    }).catch((err) => {
      if (!controller.signal.aborted)
        setState({
          key,
          data: null,
          error: err.response?.data?.error
            || 'River forecast could not be retrieved.'
        })
    })

    return () => controller.abort()
  }, [lat, lon, key, validLocation])

  const matchingData = data &&
    data.requested_latitude === lat &&
    data.requested_longitude === lon

  const validData = matchingData &&
    data.available !== false

  return (
    <article className="panel river-outlook">

      <div className="panel-header">
        <div>
          <p>HYDROLOGICAL FORECAST</p>
          <h2>7-day river discharge outlook</h2>
        </div>

        <button
          className="model-refresh-button"
          disabled={loading}
          onClick={() => setRefresh(v => v + 1)}
        >
          <RefreshCw size={16} /> Refresh
        </button>
      </div>

      <div className="river-body">

        <p className="river-location">
          Reference location: {city?.name || 'Selected location'}
        </p>

        {loading && <p>Retrieving forecast...</p>}

        {error && <p className="river-notice">{error}</p>}

        
        {matchingData && data.available === false && (
          <div role="status">
            <div className="river-notice">
              <strong>Forecast unavailable for this grid</strong>
              <p>{data.reason}</p>
              <p>
                Unavailable data does not indicate zero discharge
                or zero flood risk.
              </p>
            </div>

            <p className="river-meta">
              Model grid: {data.grid_latitude.toFixed(5)},
              {' '}{data.grid_longitude.toFixed(5)}
            </p>

            <p className="river-meta">
              Source: {data.source}
            </p>
          </div>
        )}

        {validData && (
          <>
            <div className="river-stats">

              <div className="river-stat">
                <span>First forecast day</span>
                <strong>
                  {data.forecast[0].mean.toFixed(2)}
                </strong>
                <span>m3/s</span>
              </div>

              <div className="river-stat">
                <span>Highest forecast daily mean</span>
                <strong>
                  {Math.max(
                    ...data.forecast.map(x => x.mean)
                  ).toFixed(2)}
                </strong>
                <span>m3/s</span>
              </div>

              <div className="river-stat">
                <span>Last forecast day</span>
                <strong>
                  {data.forecast[6].mean.toFixed(2)}
                </strong>
                <span>m3/s</span>
              </div>

            </div>

            <div className="river-chart">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.forecast}>
                  <CartesianGrid
                    stroke="#253544"
                    strokeDasharray="3 3"
                  />
                  <XAxis
                    dataKey="date"
                    tick={{ fill: '#a3b3c7', fontSize: 12 }}
                    tickFormatter={date => date.slice(5)}
                  />
                  <YAxis
                    tick={{ fill: '#a3b3c7', fontSize: 12 }}
                    domain={[0, 'auto']}
                  />
                  <Tooltip
                    contentStyle={{
                      background: '#101c2b',
                      borderColor: '#304354',
                      color: '#f0f6fc'
                    }}
                    formatter={(value, name) => [
                      Number(value).toFixed(2) + ' m3/s',
                      name
                    ]}
                  />
                  <Legend />
                  <Line
                    dataKey="mean"
                    name="Mean discharge"
                    stroke="#58dbe8"
                    strokeWidth={3}
                  />
                  <Line
                    dataKey="p25"
                    name="25th percentile"
                    stroke="#879ab1"
                    strokeDasharray="4 4"
                  />
                  <Line
                    dataKey="p75"
                    name="75th percentile"
                    stroke="#e6ba65"
                    strokeDasharray="4 4"
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>

            <p className="river-meta">
              Source: {data.source}
            </p>

            <p className="river-meta">
              Model grid: {data.grid_latitude.toFixed(5)},
              {' '}{data.grid_longitude.toFixed(5)}
              {' | '}Forecast dates in UTC
            </p>

            <p className="river-meta">
              Retrieved: {new Date(
                data.retrieved_at_utc
              ).toLocaleString()}
            </p>

          </>
        )}

        <p className="river-notice">
          Modelled river discharge, not a confirmed gauge measurement.
          River identity has not been independently verified.
          This is not a local inundation prediction or flood warning.
        </p>

      </div>
    </article>
  )
}
