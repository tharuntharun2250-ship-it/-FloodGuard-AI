# FloodGuard AI

FloodGuard is a Tamil Nadu weather and rainfall-monitoring dashboard. It presents Open-Meteo weather-model estimates separately from NASA satellite observations. It does not provide confirmed ground-station measurements, flood warnings, or machine-learning risk predictions.

## Run locally (Windows PowerShell)

Install the client dependencies once:

```powershell
Set-Location client
npm install
Set-Location ..
```

If the Python environment has not been created yet, run `py -3 -m venv .venv` from the project root and use its `.\.venv\Scripts\python.exe` executable for the commands below.

The numerical NASA service requires a free NASA Earthdata Login user token:

1. Create an account at [NASA Earthdata Login](https://urs.earthdata.nasa.gov/users/new).
2. In your Earthdata profile, open **Applications** and generate a user token. Earthdata user tokens expire after 60 days.
3. Copy the local template and add the token only to the backend `.env` file:

```powershell
Copy-Item backend\.env.example backend\.env
notepad backend\.env
```

Set `NASA_EARTHDATA_TOKEN=...` in `backend\.env`. Never paste the token into chat, commit it, put it in frontend source, or use a `VITE_*` variable. The backend reads the token from its process environment or this ignored local file.

Optional permanent account and user-record persistence can use MongoDB by setting `MONGODB_URI` in `backend\.env`. If it is unset, local accounts and saved analyses use the ignored `backend\.cache\auth.sqlite3` database. The URI is a credential: keep it in an ignored environment file or a hosting provider's secret store, never in source control.

Install backend dependencies from the project root:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Start the backend in one terminal:

```powershell
.\.venv\Scripts\python.exe backend\server.py
```

Start the Vite dashboard in another:

```powershell
Set-Location client
npm run dev
```

Vite proxies `/api` requests to the local backend on port `8787`. To use another port, set `PORT` in `backend\.env` and update the proxy target in `client\vite.config.js`.

The backend uses Python's standard library for data retrieval and processing, plus PyMongo for optional MongoDB account storage. Run its unit tests from the project root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend -v
```

For production, build the client with `npm run build` in `client`, then run the backend from the project root. It serves the generated `client\dist` files and the `/api` routes from the same origin.

## Rainfall analysis

The Rainfall Analytics page retrieves **GPM IMERG Early Run** (`GPM_3IMERGHHE`) numerical precipitation-rate samples through NASA CMR granule metadata and authenticated NASA GES DISC OPeNDAP scalar requests. The DDS schema and coordinate axes are discovered from NASA metadata, and the request selects only the nearest grid-cell value for each half-hour granule. The service prefers `precipitationCal` when declared; the current granule schema exposes `Grid/precipitation`. NASA GIBS rendered tiles are never used to calculate numerical rainfall.

NASA DAS metadata reports `Grid/precipitation` units as `mm/hr` and `_FillValue` as `-9999.900391`. IMERG precipitation is handled as a rainfall **rate in mm/hour** at 30-minute intervals. Each valid rate is converted to an interval amount as `rate × 0.5 hours`; the 24-, 48-, 72-hour, and seven-day accumulations sum those interval amounts. The fill value is marked missing and never included in an accumulation. Open-Meteo hourly precipitation is an **amount in mm for the preceding hour**, so it is summed directly over the corresponding UTC windows. The two products have different processing and uncertainty and are shown separately.

If any expected IMERG interval or Open-Meteo hour is missing or invalid, the corresponding full-period accumulation is reported as unavailable; the service does not substitute zero. Charts retain missing values as gaps. The latest interval is identified separately from the completed hourly accumulation windows.

City and district choices are reference points. A selection samples the nearest native 0.1-degree IMERG grid cell (approximately 10 km); district values are **not** district-wide means. IMERG is a satellite-derived estimate, not a rain gauge. Open-Meteo is a model estimate, not a station measurement.

Results are cached in an ignored SQLite database under `backend\.cache` to reduce requests: recent CMR and model data use short time-to-live periods, while older granules and archive data are cached longer. Refreshing reuses valid cached results. Retrieval may take time because a seven-day analysis uses multiple authenticated, geographically limited OPeNDAP point subsets.

NASA's direct HTTPS range download now returns genuine HDF5 bytes, and the official Harmony API returns a small geographically constrained NetCDF4 subset. The analytics backend uses authenticated OPeNDAP scalar requests, which avoid downloading full granules and can be parsed without a native HDF5 binding. The OPeNDAP ASCII constraint must use absolute dataset paths such as `/Grid/lat` and `/Grid/precipitation[time][lon][lat]`; the client preserves Bearer authorization only across HTTPS Earthdata hosts and strips it on external redirects. An earlier direct-download EULA error was resolved after authorizing **NASA GESDISC DATA ARCHIVE** in Earthdata Login.

Full direct granule downloads are not used in the analytics path because they transfer multi-megabyte files when only one grid-cell value is needed. The service caches individual point rates and model results; missing or invalid values remain unavailable rather than becoming zero.

## Satellite imagery and dashboard sources

- **NASA GIBS WMTS** supplies the date-stamped MODIS Terra true-colour and cloud-fraction imagery and the IMERG precipitation-rate visualization. Layer domains determine date availability. The IMERG GIBS layer is for visualization only; it is not the source of analytical rainfall numbers. Imagery may be near-real-time, but is not continuously live.
- **NASA GPM IMERG Early Run / GES DISC OPeNDAP** supplies numerical precipitation values. The Early product has nominal latency of approximately four hours; actual observation time and retrieval time are displayed when available.
- **Open-Meteo Forecast API** provides weather-model estimates on the main dashboard and recent hourly precipitation for comparison. **Open-Meteo Historical Weather API** provides past model/reanalysis values for older selected dates.
- **OpenStreetMap** provides the map base.

The service is limited to Tamil Nadu coordinates and is designed to run on free/local hosting. NASA numerical data access requires a valid Earthdata user token. If no token is configured or a remote product is unavailable, the UI shows an explicit error and does not display fabricated satellite values. Network access to NASA, Open-Meteo, and map tile services is required.

The satellite and rainfall pages, and the Recharts graphs, are loaded on demand to keep the initial dashboard bundle smaller.

Account registration and sign-in use salted scrypt password hashes and expiring HS256-signed JWTs in HttpOnly cookies; the token is stored by SHA-256 hash for server-side revocation. Set a stable `JWT_SECRET` of at least 32 bytes to preserve session verification across backend restarts and instances. Account routes validate browser origins, login is throttled per backend process, and password changes revoke other sessions. For HTTPS set `SESSION_COOKIE_SECURE=true`; for a cross-site Vercel-to-Render deployment also set `SESSION_COOKIE_SAMESITE=None` and configure `DASHBOARD_ORIGINS` with the exact deployed frontend origin. Set `AUTH_REGISTRATION_ENABLED=false` to turn off new account creation. Local SQLite is the development fallback; MongoDB is selected only when `MONGODB_URI` is configured, and a configured but unreachable MongoDB service fails explicitly rather than switching databases.

Signed-in users can save rainfall analyses, flood-analysis results, locations, and report metadata from the UI. `/api/user/records` filters, lists, and deletes records using the authenticated owner ID; logged-out requests receive HTTP 401 and one user cannot retrieve or delete another user's records. Local SQLite and MongoDB store the same record structure.

## Sentinel-1 flood study

The Flood Detection page discovers archived **NASA OPERA Sentinel-1 RTC-S1** acquisitions through the public [ASF Search API](https://docs.asf.alaska.edu/api/keywords/) for a Chennai study box. Catalog metadata and ASF browse PNGs are public. The page provides actual acquisition timestamps, same-track/tile selection, and a swipe comparison of the browse previews; those PNGs are display-only and are not used in the numerical analysis.

The catalog currently supplies a compatible Sentinel-1A descending-orbit pair on tile `T092-196460-IW1` for the Cyclone Michaung study: 30 Nov 2023 before the reported 5 Dec landfall and 17 Jan 2024 after it. Pair selection requires the catalog's actual scene footprint to contain the Chennai reference location; adjacent burst tiles that only intersect the broad search box are not used. The post-event pass is 43 days after landfall. It cannot establish the peak December inundation extent; that temporal limitation is shown in the UI.

Authenticated numerical access is implemented with the documented `asf_search.ASFSession().auth_with_token(...)` flow. The backend obtains each product's HTTPS VH GeoTIFF URL from ASF metadata, downloads only the selected pre/post burst rasters, and caches them under the ignored `backend\.cache` directory. Tokens remain server-side in `backend\.env`; they are not returned to the browser or written into logs.

The downloaded files were inspected before analysis. Their GeoTIFF metadata identifies a single-band Float32 **VH gamma0 normalized backscatter** layer in linear intensity, with radiometric terrain correction applied, a 30 m grid, and `EPSG:32644` (meter-based UTM). NoData and non-positive values are excluded. Values are converted to dB for classification; a 3×3 median filter is applied, then one pooled Otsu threshold is calculated from both acquisitions. The overlay contains pixels changing from above to at/below that threshold. Candidate polygons are generated from the resulting mask, and area is calculated from the projected pixel dimensions.

The output is deliberately named **experimental radar change candidates**, not flood extent. The chosen post-event pass is 43 days after the event date, so the pair cannot measure peak Michaung flooding or attribute later changes to the cyclone. The reported candidate area applies only to common valid pixels: the latest run had 31.3% valid study-area coverage; the rest is missing, invalid, or outside the shared scene swath and is not extrapolated. Stable low-backscatter pixels are excluded by the change condition, but no independent permanent-water reference mask was applied. No separate slope or layover/shadow mask was retrieved; only common-valid and NoData masks are applied. The unsupervised candidates have not been validated against ground truth and are not a warning, confirmed inundation, or verified flood map.

The optional SAR processing environment is separate from the standard-library dashboard backend. Install it only when running the Phase 4 processing path:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-sar.txt
```

ASF data downloads use Earthdata Login. The same account that issued the backend token must have authorized the ASF application and accepted any displayed data-use terms. Direct HTTPS range access and full selected-raster downloads have now succeeded. If a later request returns 401/403, verify that authorization is still active. This is separate from the NASA GES DISC and Harmony authorizations used for IMERG. Keep `NASA_EARTHDATA_TOKEN` only in `backend\.env`; the repository `.gitignore` excludes that file. Never put it in frontend code or send it in chat.

The freely downloadable [JRC Global Surface Water Occurrence product](https://global-surface-water.appspot.com/download) could provide an independent permanent-water reference mask in a later iteration; it is not applied here. Google Earth Engine and paid data services are not used.

Copernicus Data Space's [Sentinel-1 GRD STAC collection](https://stac.dataspace.copernicus.eu/v1/) was also evaluated. Catalog discovery works, but the tested COG asset access returned HTTP 403 without CDSE account/S3 credentials, so this application uses ASF catalog discovery instead. No CDSE credentials are configured or sent.

Flood warnings and machine-learning predictions are not implemented.

## Reports and model readiness

Rainfall Analytics can export the returned analysis as CSV or as a standalone, printable HTML report. The HTML report carries the API's observed time windows, retrieval time, source attribution, separate IMERG and Open-Meteo totals, coverage/missing-interval details, and the limitations above. It does not add values that were absent from the source response. Use the browser's print dialog to save the HTML report as PDF.

The AI Risk Assessment page does not currently produce a flood-risk score or prediction. No independently verified, licensed flood-extent labels are configured. Rainfall estimates and experimental Sentinel-1 change candidates are not training ground truth. The optional `backend\train_flood_model.py` pipeline requires a licensed CSV with event IDs and spatial block IDs, rejects missing provenance, fits preprocessing only within each training fold, and records event-held-out and spatial-block-held-out Random Forest metrics. There are no actual model evaluation results until real, independently verified labels are supplied. Even a trained artifact remains gated until provenance and metrics are reviewed and both `FLOOD_MODEL_REVIEWED=true` and `FLOOD_MODEL_PREDICTIONS_ENABLED=true` are explicitly set.

The public Sen1Floods11 documentation describes hand-labeled Sentinel-1 chips, but its complete bucket is about 14 GB and the repository documentation did not establish a clear data license for this use. It was not downloaded or used. NASA/Cloud to Street's Global Flood Database covers 2000–2018, so it cannot supply a Michaung 2023 label; its documented catalog is hosted in Google Earth Engine, which is not enabled for this project. No external labels are bundled or inferred from the current radar-change overlay.

## Deployment preparation

The root `Dockerfile` builds the Vite client and runs the backend as a non-root user. `docker-compose.yml` provides a local MongoDB service and binds both published ports to loopback. For local Compose, copy `.env.example` to `.env` and set unique MongoDB credentials; the optional ignored `backend\.env` supplies the NASA token to the container without copying that file into the image:

```powershell
Copy-Item .env.example .env
notepad .env
docker compose up --build
```

For local Compose, use a long random URI-safe password for the Mongo root account. For a public deployment, use a hosting provider's secret store and a least-privilege MongoDB application user, terminate HTTPS at a trusted proxy, set `SESSION_COOKIE_SECURE=true`, use `SESSION_COOKIE_SAMESITE=None` for a separate frontend domain, and configure `DASHBOARD_ORIGINS` to the exact public origin. Set frontend `VITE_API_BASE_URL` to the backend origin when frontend and API are deployed separately. Do not expose the local Compose MongoDB port publicly. The GitHub Actions workflow runs backend tests, client tests/lint/build, and a container build.

## Documentation

- [NASA GPM data directory](https://gpm.nasa.gov/data/directory)
- [IMERG V07 technical documentation](https://gpm.nasa.gov/resources/documents/imerg-v07-technical-documentation)
- [IMERG V07 applications FAQ](https://gpm.nasa.gov/resources/documents/imerg-v07-faq-applications-users)
- [NASA GES DISC IMERG Early dataset record](https://disc.gsfc.nasa.gov/datasets/GPM_3IMERGHHE_07/summary)
- [NASA Earthdata user-token guide](https://urs.earthdata.nasa.gov/documentation/for_users/user_token)
- [NASA Harmony API documentation](https://harmony.earthdata.nasa.gov/docs)
- [NASA GIBS API documentation](https://nasa-gibs.github.io/gibs-api-docs/)
- [ASF Search API keywords](https://docs.asf.alaska.edu/api/keywords/)
- [ASF Search Python client and Earthdata token authentication](https://docs.asf.alaska.edu/asf_search/basics/)
- [ASF Sentinel-1 RTC product guide](https://hyp3-docs.asf.alaska.edu/guides/rtc_product_guide/)
- [Sen1Floods11 dataset documentation](https://github.com/cloudtostreet/Sen1Floods11)
- [Global Flood Database catalog documentation](https://developers.google.com/earth-engine/datasets/catalog/GLOBAL_FLOOD_DB_MODIS_EVENTS_V1)
- [NASA OPERA project information](https://www.jpl.nasa.gov/go/opera)
- [NASA Earthdata application authorization](https://urs.earthdata.nasa.gov/documentation/for_users/what_is_app_auth)
- [JRC Global Surface Water data downloads and usage guide](https://global-surface-water.appspot.com/download)
- [Copernicus Data Space STAC API](https://documentation.dataspace.copernicus.eu/APIs/STAC.html)
- [Open-Meteo forecast API](https://open-meteo.com/en/docs)
- [Open-Meteo historical weather API](https://open-meteo.com/en/docs/historical-weather-api)
