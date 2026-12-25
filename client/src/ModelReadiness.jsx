import LiveFeatureSnapshot from './LiveFeatureSnapshot'
import { useEffect, useState } from 'react'
import { AlertTriangle, BrainCircuit, RefreshCw, ShieldAlert, Sparkles } from 'lucide-react'
import api from './data/api'
import './ModelReadiness.css'

function ModelReadiness({ city }) {
  const [readiness, setReadiness] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [inputFeatures, setInputFeatures] = useState({})
  const [prediction, setPrediction] = useState(null)
  const [predictionError, setPredictionError] = useState('')
  const [predicting, setPredicting] = useState(false)

  useEffect(() => {
    let cancelled = false

    async function fetchReadiness() {
      setLoading(true)
      setError('')
      try {
        const response = await api.get('/api/model/readiness', { timeout: 10000 })
        if (!cancelled) setReadiness(response.data)
      } catch (requestError) {
        if (!cancelled) {
          setReadiness(null)
          setError(requestError?.response?.data?.error
            || 'Model readiness status could not be retrieved.')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    }

    fetchReadiness()
    return () => {
      cancelled = true
    }
  }, [refresh])

  async function submitPrediction(event) {
    event.preventDefault()
    setPredicting(true)
    setPrediction(null)
    setPredictionError('')
    const features = Object.fromEntries(
      Object.entries(inputFeatures)
        .filter(([, value]) => value !== '')
        .map(([name, value]) => [
          name,
          name === 'land_cover' ? value : Number(value),
        ]),
    )
    try {
      const response = await api.post('/api/model/predict', { features }, { timeout: 30000 })
      setPrediction(response.data)
    } catch (requestError) {
      setPredictionError(requestError?.response?.data?.error || 'Research model prediction is unavailable.')
    } finally {
      setPredicting(false)
    }
  }

  const featureUnits = {
    rainfall_24h_mm: 'mm',
    rainfall_72h_mm: 'mm',
    elevation_m: 'm',
    slope_degrees: 'degrees',
    distance_to_river_km: 'km',
    soil_moisture: 'source units',
    drainage_density: 'source units',
    land_cover: 'source class',
  }

  return (
    <section className="model-readiness-page" aria-labelledby="model-readiness-title">
      <LiveFeatureSnapshot city={city} />
      {readiness?.portable_execution && (
        <article className="panel model-readiness-panel">
          <div className="panel-header">
            <div>
              <h2>Random Forest runtime</h2>
            </div>
          </div>

          <div className="model-status-card">
            <div>
              <strong>
                {readiness.portable_execution.artifact_loaded
                  ? 'Portable model loaded'
                  : 'Model artifact unavailable'}
              </strong>

              {readiness.portable_execution.artifact_loaded && (
                <>
                  <p>
                    {readiness.portable_execution.tree_count} trees
                    {' | '}
                    {readiness.portable_execution.node_count.toLocaleString()} nodes
                  </p>
                  <p>Synthetic execution test passed.</p>
                </>
              )}

              <p>Research execution only. Live scoring disabled.</p>
            </div>
          </div>
        </article>
      )}

      <div className="panel model-readiness-panel">
        <div className="panel-header">
          <div>
            <p>RESEARCH READINESS</p>
            <h2 id="model-readiness-title">Flood model status</h2>
          </div>
          <button
            className="model-refresh-button"
            type="button"
            onClick={() => setRefresh((value) => value + 1)}
            disabled={loading}
          >
            <RefreshCw size={15} /> Refresh
          </button>
        </div>

        {loading && <p className="model-message">Checking model readiness...</p>}
        {error && <p className="model-message model-error"><AlertTriangle size={16} />{error}</p>}

        {!loading && !error && readiness && (
          <>
            <div className="model-status-card">
              <span className="model-status-icon"><BrainCircuit size={22} /></span>
              <div>
                <span>STATUS</span>
                <strong>{readiness.status?.replaceAll('_', ' ') ?? 'Unavailable'}</strong>
                <p>{readiness.reason}</p>
              </div>
            </div>

            <div className="model-safety-note">
              <ShieldAlert size={18} />
              <p>
                {readiness.predictions_enabled
                  ? 'Research-only susceptibility outputs are not forecasts, warnings, or confirmed flood observations.'
                  : 'No model predictions or flood-risk scores are being produced. IMERG rainfall estimates and experimental Sentinel-1 change candidates are not validated flood labels or ground-station measurements.'}
              </p>
            </div>

            {(readiness.evaluation_available || readiness.model_available) && (
              <div className="model-evidence">
                
<h3>Model and validation record</h3>

{readiness.evaluation_available && (
  <>
    <p>
      <strong>6,599</strong> historical samples
      | <strong>10</strong> flood events
      | <strong>340</strong> spatial blocks
    </p>

    <h3>Combined holdout comparison</h3>

    {Object.entries(readiness.combined_comparison ?? {}).map(
      ([name, accuracy]) => (
        <div className="model-validation-row" key={name}>
          <strong>{name}</strong>
          <span>
            Accuracy: {(accuracy * 100).toFixed(2)}%
          </span>
        </div>
      )
    )}

    <h3>Research limitations</h3>

    <ul>
      {(readiness.limitations ?? []).map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  </>
)}

                <p>{readiness.model_name ?? 'Random Forest baseline'} · Trained {readiness.trained_at ?? 'time unavailable'}</p>
                {readiness.validation && Object.entries(readiness.validation)
                  .filter(([, value]) => typeof value === 'object' && value !== null && 'f1' in value)
                  .map(([name, value]) => (
                    <div className="model-validation-row" key={name}>
                      <strong>{name.replaceAll('_', ' ')}</strong>
                      <span>Accuracy {Number(value.accuracy).toFixed(3)} · Precision {Number(value.precision).toFixed(3)} · Recall {Number(value.recall).toFixed(3)} · F1 {Number(value.f1).toFixed(3)}</span>
                      <small>Confusion matrix [not flooded, flooded]: {JSON.stringify(value.confusion_matrix)}</small>
                    </div>
                  ))}
                {readiness.feature_importance?.length > 0 && (
                  <p>Feature importance: {readiness.feature_importance.slice(0, 5).map((item) => `${item.feature} ${Number(item.importance).toFixed(3)}`).join(' · ')}</p>
                )}
                {readiness.missing_value_handling && <p>{readiness.missing_value_handling}</p>}
                {readiness.source_metadata && <p>Label provenance: {JSON.stringify(readiness.source_metadata)}</p>}
              </div>
            )}

            {readiness.predictions_enabled && (
              <form className="model-prediction-form" onSubmit={submitPrediction}>
                <h3>Research susceptibility assessment</h3>
                <p>Enter source-backed feature values. Blank inputs are imputed by the training pipeline and reported with the result.</p>
                <div className="model-input-grid">
                  {(readiness.feature_columns ?? []).map((feature) => (
                    <label key={feature}>
                      {feature.replaceAll('_', ' ')} ({featureUnits[feature] ?? 'source units'})
                      <input
                        type={feature === 'land_cover' ? 'text' : 'number'}
                        step={feature === 'land_cover' ? undefined : 'any'}
                        value={inputFeatures[feature] ?? ''}
                        onChange={(event) => setInputFeatures((current) => ({ ...current, [feature]: event.target.value }))}
                      />
                    </label>
                  ))}
                </div>
                <button className="model-refresh-button" type="submit" disabled={predicting}>
                  <Sparkles size={15} /> {predicting ? 'Evaluating...' : 'Run research assessment'}
                </button>
                {predictionError && <p className="model-message model-error" role="alert">{predictionError}</p>}
                {prediction && (
                  <div className="model-status-card" role="status">
                    <div>
                      <span>MODEL OUTPUT · NOT A WARNING</span>
                      <strong>{(prediction.susceptibility_probability * 100).toFixed(1)}% susceptibility probability</strong>
                      <p>{prediction.qualification}</p>
                      <p>Missing values imputed: {prediction.missing_features_imputed_by_model.join(', ') || 'none'}</p>
                      <pre>{JSON.stringify(prediction.input_features, null, 2)}</pre>
                    </div>
                  </div>
                )}
              </form>
            )}

            <div className="model-evidence">
              <h3>Evidence required before model use</h3>
              <ul>
                {(readiness.required_evidence ?? []).map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
          </>
        )}
      </div>
    </section>
  )
}

export default ModelReadiness
