
import { useEffect, useState } from 'react'
import api from './data/api'

export default function RecentEvaluation() {
  const [report, setReport] = useState(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    const controller = new AbortController()

    api.get('/api/model/recent-evaluation', {
      signal: controller.signal,
      timeout: 10000
    }).then(({data}) => {
      if (!controller.signal.aborted) setReport(data)
    }).catch(() => {
      if (!controller.signal.aborted) setError(true)
    })

    return () => controller.abort()
  }, [])

  return (
    <article className="panel river-outlook">
      <div className="panel-header">
        <div>
          <p>RESEARCH VALIDATION</p>
          <h2>Recent-event model evaluation</h2>
        </div>
      </div>

      <div className="river-body">

        {error && <p>Evaluation report unavailable.</p>}

        {!error && !report && <p>Loading evaluation...</p>}

        {report && (
          <>
            <div className="river-stats">

              <div className="river-stat">
                <span>Accuracy</span>
                <strong>
                  {(report.metrics.accuracy * 100).toFixed(2)}%
                </strong>
                <span>
                  Baseline: {(report.metrics.majority_baseline * 100).toFixed(2)}%
                </span>
              </div>

              <div className="river-stat">
                <span>Flooded candidates detected</span>
                <strong>
                  {report.metrics.confusion_matrix[1][1]}/{report.flooded_samples}
                </strong>
              </div>

              <div className="river-stat">
                <span>Balanced accuracy</span>
                <strong>
                  {(report.metrics.balanced_accuracy * 100).toFixed(2)}%
                </strong>
              </div>

            </div>

            <p className="river-meta">
              {report.samples} samples |
              {' '}{report.events} event |
              {' '}{report.spatial_blocks} spatial blocks
            </p>

            <p className="river-notice">
              Exploratory satellite-label evaluation.
              Reliable local flood prediction has not been established.
              AI risk predictions remain disabled.
            </p>
          </>
        )}
      </div>
    </article>
  )
}
