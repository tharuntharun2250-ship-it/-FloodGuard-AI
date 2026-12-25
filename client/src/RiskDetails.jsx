
import { useState } from 'react'
import './RiskDetails.css'

export default function RiskDetails({ title, children }) {
  const [opened, setOpened] = useState(false)

  return (
    <details
      className="risk-disclosure"
      onToggle={event => setOpened(event.currentTarget.open)}
    >
      <summary>{title}</summary>
      <div className="risk-disclosure-content">
        {opened && children}
      </div>
    </details>
  )
}
