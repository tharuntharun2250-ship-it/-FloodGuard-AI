import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

function WeatherForecastChart({ data }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={data} margin={{ top: 12, right: 4, left: -22, bottom: 0 }}>
        <defs>
          <linearGradient id="rainFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.38} />
            <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="#1b2a3d" strokeDasharray="3 5" vertical={false} />
        <XAxis dataKey="time" stroke="#64748b" tick={{ fill: '#718096', fontSize: 11 }} tickLine={false} axisLine={false} />
        <YAxis stroke="#64748b" tick={{ fill: '#718096', fontSize: 11 }} tickLine={false} axisLine={false} />
        <Tooltip
          contentStyle={{ background: '#111b2b', border: '1px solid #26374d', borderRadius: 8 }}
          labelStyle={{ color: '#94a3b8' }}
          formatter={(value) => [value == null ? 'Unavailable' : `${value} mm`, 'Model precipitation']}
        />
        <Area type="monotone" dataKey="rain" stroke="#22d3ee" strokeWidth={2} fill="url(#rainFill)" connectNulls={false} />
      </AreaChart>
    </ResponsiveContainer>
  )
}

export default WeatherForecastChart
