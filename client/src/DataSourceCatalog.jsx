import './DataSourceCatalog.css'

const SOURCES = [
  {
    "name": "NASA GPM IMERG",
    "provider": "NASA / GES DISC",
    "type": "Satellite estimate",
    "purpose": "Rainfall intensity and 24-hour, 48-hour, 72-hour and seven-day rainfall accumulations.",
    "frequency": "30-minute product with delivery latency",
    "limitation": "Satellite-derived precipitation estimates, not rain-gauge measurements.",
    "url": "https://gpm.nasa.gov/data/imerg"
  },
  {
    "name": "Google Earth Engine",
    "provider": "Google",
    "type": "Processing platform",
    "purpose": "Processes geographical datasets and extracts terrain features for selected locations.",
    "frequency": "On-demand processing",
    "limitation": "Availability depends on dataset coverage and Earth Engine access.",
    "url": "https://earthengine.google.com/"
  },
  {
    "name": "NASA SRTM",
    "provider": "NASA / USGS",
    "type": "Terrain dataset",
    "purpose": "Provides elevation data and derived terrain slope for flood susceptibility research.",
    "frequency": "Static terrain dataset",
    "limitation": "Terrain may have changed since the original survey. Not a current water-level measurement.",
    "url": "https://developers.google.com/earth-engine/datasets/catalog/USGS_SRTMGL1_003"
  },
  {
    "name": "HydroSHEDS",
    "provider": "WWF HydroSHEDS",
    "type": "Hydrological dataset",
    "purpose": "Provides flow accumulation information used to calculate the experimental drainage density proxy.",
    "frequency": "Static geographical dataset",
    "limitation": "The calculated drainage proxy is not a surveyed local drainage network.",
    "url": "https://developers.google.com/earth-engine/datasets/catalog/WWF_HydroSHEDS_15ACC"
  },
  {
    "name": "Sentinel-1 SAR",
    "provider": "ESA / Copernicus",
    "type": "Experimental detection",
    "purpose": "Radar imagery comparison for identifying potential changes in surface water extent.",
    "frequency": "Satellite acquisition dependent",
    "limitation": "Detected change candidates are not independently confirmed flood boundaries.",
    "url": "https://www.esa.int/missions/about-us/directorates/earth-observation-programmes/copernicus/sentinel-1"
  },
  {
    "name": "Copernicus GloFAS",
    "provider": "Copernicus via Open-Meteo",
    "type": "River forecast",
    "purpose": "Provides modelled seven-day river discharge forecasts with ensemble percentile estimates.",
    "frequency": "Forecast cycle dependent",
    "limitation": "Not a gauge measurement or a prediction of local street-level inundation.",
    "url": "https://global-flood.emergency.copernicus.eu/"
  },
  {
    "name": "NDMA SACHET",
    "provider": "Government of India",
    "type": "Official alerts",
    "purpose": "Retrieves government disaster alert documents for Tamil Nadu, including severity and expiry information.",
    "frequency": "Checked every five minutes on the alert page",
    "limitation": "An empty or incomplete feed does not constitute an all-clear.",
    "url": "https://sachet.ndma.gov.in/"
  },
  {
    "name": "Global Flood Monitoring",
    "provider": "Copernicus Emergency Management Service",
    "type": "Research evaluation",
    "purpose": "Provides satellite-derived flood extent layers used in recent-event model evaluation.",
    "frequency": "Satellite acquisition dependent",
    "limitation": "Flood extent candidates require quality filtering and independent review.",
    "url": "https://global-flood.emergency.copernicus.eu/technical-information/glofas-gfm/"
  },
  {
    "name": "Global Flood Database",
    "provider": "Global Flood Database / MODIS",
    "type": "Historical training",
    "purpose": "Provides historical satellite-derived flood labels for the Random Forest research model.",
    "frequency": "Historical archive",
    "limitation": "Not ground-verified labels. Dataset and model licensing review remains necessary.",
    "url": "https://developers.google.com/earth-engine/datasets/catalog/GLOBAL_FLOOD_DB_MODIS_EVENTS_V1"
  }
]

export default function DataSourceCatalog() {
  return (
    <section
      className="panel source-catalog"
      aria-labelledby="source-catalog-title"
    >
      <div className="source-catalog-header">
        <div>
          <h2 id="source-catalog-title">
            Additional data sources
          </h2>
          <p>
            Observation, forecasting, geographical and
            research datasets used by FloodGuard AI.
          </p>
        </div>
      </div>

      <div className="source-catalog-grid">

        {SOURCES.map((source) => (
          <article
            className="source-catalog-card"
            key={source.name}
          >
            <div className="source-catalog-card-header">
              <div>
                <h3>{source.name}</h3>
                <p>{source.provider}</p>
              </div>

              <span className="source-type">
                {source.type}
              </span>
            </div>

            <div className="source-detail">
              <strong>Purpose</strong>
              <p>{source.purpose}</p>
            </div>

            <div className="source-detail">
              <strong>Data frequency</strong>
              <p>{source.frequency}</p>
            </div>

            <div className="source-limitation">
              {source.limitation}
            </div>

            <a
              href={source.url}
              target="_blank"
              rel="noopener noreferrer"
              className="source-official-link"
            >
              Official source
            </a>

          </article>
        ))}

      </div>

      <div className="source-catalog-notice">
        This catalog identifies configured and historical
        data sources. It is not a live service health check.
        Current availability and observation timestamps are
        provided on the relevant analysis pages.
        Live Random Forest flood-risk predictions remain disabled.
      </div>

    </section>
  )
}
